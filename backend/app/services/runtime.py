from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

from app.models.schemas import Approval, Run, RunState
from app.services.audit import AuditLogger, CostLedger, TraceStore
from app.services.clock import ensure_utc, utcnow
from app.services.delivery import (
    ApprovalNotFoundError,
    ApprovalService,
    ApprovalStateError,
    DeliveryResult,
    DeliveryService,
    check_binding,
)
from app.services.model_config import (
    default_model_config,
    public_model_config,
    update_model_config,
)
from app.services.orchestrator import RunOrchestrator
from app.services.policy import PolicyEngine
from app.services.scheduler import (
    InMemoryLeaderLock,
    InMemoryQueue,
    Scheduler,
)
from app.services.worker import RunWorker
from app.tools.gateway import ToolGateway


class DuplicateRunError(ValueError):
    """An idempotency key was already enqueued."""


class SpecNotFoundError(KeyError):
    """Spec (or pinned version) does not exist."""


class SpecNotPublishedError(ValueError):
    """Spec exists but is not published."""


def _default_spec_resolver(spec_id: str, version: int | None) -> Any:
    from app.api.routes import specs as specs_routes

    return specs_routes.get_spec_version(spec_id, version)


class Runtime:
    """Wires scheduler, worker, orchestrator, approvals, delivery and traces."""

    def __init__(
        self,
        *,
        resolver: Callable[[str], list[str]] | None = None,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
        queue: Any | None = None,
        leader_lock: Any | None = None,
        audit: AuditLogger | None = None,
        cost_ledger: CostLedger | None = None,
        trace_store: TraceStore | None = None,
        policy: PolicyEngine | None = None,
        gateway: ToolGateway | None = None,
        orchestrator: RunOrchestrator | None = None,
        spec_resolver: Callable[[str, int | None], Any] | None = None,
        spec_provider: Callable[[], list[Any]] | None = None,
        now: Callable[[], datetime] | None = None,
        max_cost_usd: float | None = None,
    ) -> None:
        self._now = now or utcnow
        self.allowed_domains = list(allowed_domains) if allowed_domains is not None else None
        self.blocked_domains = list(blocked_domains) if blocked_domains is not None else None
        self.spec_resolver = spec_resolver or _default_spec_resolver
        self.schedule_enabled = False
        self.last_tick: datetime | None = None
        self.scheduler_error: str | None = None
        self.model_config = default_model_config()
        self.runs: dict[str, Run] = {}
        self._last_delivery: DeliveryResult | None = None

        if orchestrator is not None:
            self.orchestrator = orchestrator
            if hasattr(orchestrator, "model_config"):
                orchestrator.model_config = self.model_config
            self.audit = orchestrator.audit
            self.cost_ledger = orchestrator.cost_ledger
            self.trace_store = orchestrator.trace_store
            self.gateway = orchestrator.gateway
            self.policy = orchestrator.policy
            self.approvals = orchestrator.approvals
            self.delivery = orchestrator.delivery
            if self.orchestrator.spec_resolver is None:
                self.orchestrator.spec_resolver = self.spec_resolver
        else:
            self.audit = audit or AuditLogger()
            self.cost_ledger = cost_ledger or CostLedger()
            self.trace_store = trace_store or TraceStore()
            self.policy = policy or PolicyEngine()
            self.gateway = gateway or ToolGateway(
                resolver=resolver,
                allowed_domains=self.allowed_domains,
                blocked_domains=self.blocked_domains,
                audit=self.audit,
                cost_ledger=self.cost_ledger,
                now=self._now,
            )
            self.approvals = ApprovalService(audit=self.audit, now=self._now)
            self.delivery = DeliveryService(
                gateway=self.gateway,
                policy=self.policy,
                approvals=self.approvals,
                audit=self.audit,
                cost_ledger=self.cost_ledger,
                trace_store=self.trace_store,
                now=self._now,
            )
            orchestrator_kwargs: dict[str, Any] = {
                "gateway": self.gateway,
                "policy": self.policy,
                "approvals": self.approvals,
                "delivery": self.delivery,
                "audit": self.audit,
                "cost_ledger": self.cost_ledger,
                "trace_store": self.trace_store,
                "spec_resolver": self.spec_resolver,
                "allowed_domains": self.allowed_domains,
                "blocked_domains": self.blocked_domains,
                "model_config": self.model_config,
                "now": self._now,
            }
            if max_cost_usd is not None:
                orchestrator_kwargs["max_cost_usd"] = max_cost_usd
            self.orchestrator = RunOrchestrator(**orchestrator_kwargs)

        self.queue = queue or InMemoryQueue()
        self.leader_lock = leader_lock or InMemoryLeaderLock(now=self._now)
        self.worker = RunWorker(
            queue=self.queue,
            orchestrator=self.orchestrator,
            run_store=self.runs,
            spec_resolver=self.spec_resolver,
            audit=self.audit,
            now=self._now,
            allowed_domains=self.allowed_domains,
            blocked_domains=self.blocked_domains,
        )
        self.scheduler = Scheduler(
            spec_provider=spec_provider or self._published_specs,
            queue=self.queue,
            leader_lock=self.leader_lock,
            audit=self.audit,
            now=self._now,
        )

    def _published_specs(self) -> list[Any]:
        from app.api.routes import specs as specs_routes

        return specs_routes.list_published_specs()

    def get_spec(self, spec_id: str, version: int | None = None) -> Any:
        return self.spec_resolver(spec_id, version)

    def _resolve_current(self, spec_id: str) -> Any:
        return self.spec_resolver(spec_id, None)

    def create_run(
        self,
        spec_id: str,
        spec_version: int | None = None,
        *,
        scheduled_at: datetime | None = None,
        process: bool = True,
        run_id: str | None = None,
        trace_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> Run:
        spec = (
            self.spec_resolver(spec_id, int(spec_version))
            if spec_version is not None
            else self._resolve_current(spec_id)
        )
        if spec is None:
            raise SpecNotFoundError(f"spec not found: {spec_id}")
        status = getattr(getattr(spec, "status", None), "value", getattr(spec, "status", None))
        if str(status).lower() != "published":
            raise SpecNotPublishedError(f"spec is not published (status={status})")
        version = int(getattr(spec, "version", spec_version or 1))
        if spec_version is not None and version != int(spec_version):
            raise SpecNotFoundError(f"spec version not found: {spec_id} v{spec_version}")

        run_id = run_id or str(uuid.uuid4())
        trace_id = trace_id or str(uuid.uuid4())
        when = ensure_utc(scheduled_at or self._now()).replace(second=0, microsecond=0)
        key = idempotency_key or f"manual:{spec_id}:{run_id}"
        message = self.scheduler.enqueue_spec(
            spec,
            run_id=run_id,
            trace_id=trace_id,
            scheduled_at=when,
            idempotency_key=key,
        )
        if message is None:
            raise DuplicateRunError(f"run already enqueued: {key}")

        run = Run(
            id=run_id,
            spec_id=str(spec.id),
            spec_version=version,
            state=RunState.QUEUED,
            scheduled_at=when,
            trace_id=trace_id,
        )
        self.runs[run.id] = run
        if process:
            self.worker.drain()
        return self.runs.get(run_id, run).model_copy(deep=True)

    def tick(self, now: datetime | None = None) -> list[Run]:
        self.scheduler.enqueue_due(now)
        return self.worker.drain()

    def get_run(self, run_id: str) -> Run | None:
        run = self.runs.get(run_id)
        return run.model_copy(deep=True) if run is not None else None

    def list_runs(self) -> list[Run]:
        return [run.model_copy(deep=True) for run in self.runs.values()]

    def get_trace_for_run(self, run_id: str) -> dict[str, Any] | None:
        run = self.runs.get(run_id)
        if run is None:
            return None
        trace = self.trace_store.get(run.trace_id)
        if trace is not None:
            trace["audit"] = self.audit.events_for(run.trace_id)
        return trace

    def _update_run_trace(
        self,
        run: Run,
        *,
        state: RunState,
        error: str | None = None,
    ) -> None:
        run.state = state
        run.error = error
        run.finished_at = ensure_utc(self._now())
        self.runs[run.id] = run
        trace = self.trace_store.get(run.trace_id)
        if trace is not None:
            calls = self.gateway.calls_for(run.trace_id)
            if calls:
                trace["tool_calls"] = calls
                trace["tool_call_count"] = len(calls)
                run.tool_calls = max(run.tool_calls, len(calls))
            approval_snapshot = (
                self.approvals.find(run.approval_id) if run.approval_id else None
            )
            trace.update(
                {
                    "state": state.value,
                    "error": error,
                    "finished_at": run.finished_at.isoformat(),
                    "cost_usd": run.cost_usd,
                    "cost_entries": self.cost_ledger.entries_for(run.trace_id),
                    "tool_calls": trace.get("tool_calls", []),
                    "tool_call_count": trace.get("tool_call_count", run.tool_calls),
                    "approval": (
                        approval_snapshot.model_dump(mode="json")
                        if approval_snapshot is not None
                        else trace.get("approval")
                    ),
                }
            )
            if run.approval_id:
                delivery = self._last_delivery
                if delivery is not None and delivery.approval_id == run.approval_id:
                    trace["delivery"] = delivery.to_dict()
            if "budget" in trace:
                trace["budget"].update(cost_usd=run.cost_usd, tool_calls=run.tool_calls)
            self.trace_store.save(run.trace_id, trace)
        self.audit.emit(run.trace_id, "run.finished", run_id=run.id, state=state.value,
                        cost_usd=run.cost_usd, approval_id=run.approval_id)

    def bound_run(self, approval_id: str) -> Run:
        self.refresh_approvals()
        approval = self.approvals.get(approval_id)
        ctx = self.approvals.context_for(approval_id)
        check_binding(approval, ctx)
        run = self.runs.get(approval.run_id)
        if (not run or run.state != RunState.AWAITING_APPROVAL or run.approval_id != approval.id
                or run.spec_version != ctx["spec_version"] or run.spec_id != ctx["spec_id"]
                or run.trace_id != ctx["trace_id"] or approval.status != "pending"):
            raise ApprovalStateError("运行已结束或未关联此审批")
        trace = self.trace_store.get(run.trace_id) or {}
        spec = self.spec_resolver(run.spec_id, run.spec_version)
        if (not spec or spec.status != "published" or trace.get("state") != "awaiting_approval"
                or trace.get("approval") != approval.model_dump(mode="json")
                or not (trace.get("policy") or {}).get("allowed")):
            raise ApprovalStateError("发布版本或审批凭据无效")
        return run

    def cancel_pending(self, spec_id: str) -> None:
        self.refresh_approvals()
        for run in self.runs.values():
            if run.spec_id == spec_id and run.state == RunState.AWAITING_APPROVAL:
                self.approvals.cancel(run.approval_id)
                self._update_run_trace(run, state=RunState.CANCELLED)


    def approve_and_deliver(
        self, approval_id: str
    ) -> tuple[Approval, DeliveryResult, Run | None]:
        self.bound_run(approval_id)
        approval = self.approvals.approve(approval_id)

        context = self.approvals.context_for(approval_id)
        trace_id = context.get("trace_id")
        delivery_result = self.delivery.deliver(approval_id)
        self._last_delivery = delivery_result

        run_id = approval.run_id or context.get("run_id")
        run = self.runs.get(run_id) if run_id else None
        if run is not None:
            run.approval_id = approval.id
            if trace_id:
                ledger_total = self.cost_ledger.total_for(trace_id)
                if ledger_total > 0:
                    run.cost_usd = ledger_total
            if delivery_result.success:
                self._update_run_trace(run, state=RunState.DELIVERED, error=None)
                self.audit.emit(
                    trace_id or run.trace_id,
                    "run.delivered",
                    run_id=run.id,
                    approval_id=approval.id,
                    message_id=(delivery_result.receipt or {}).get("message_id"),
                    attempts=delivery_result.attempts,
                )
            elif delivery_result.status == "delivery_failed":
                self._update_run_trace(
                    run, state=RunState.DELIVERY_FAILED, error=delivery_result.error
                )
            else:
                self._update_run_trace(run, state=RunState.FAILED, error=delivery_result.error)
        updated = self.approvals.get(approval_id)
        return updated, delivery_result, (run.model_copy(deep=True) if run is not None else None)

    def reject_approval(self, approval_id: str) -> tuple[Approval, Run | None]:
        self.bound_run(approval_id)
        approval = self.approvals.reject(approval_id)
        context = self.approvals.context_for(approval_id)
        trace_id = context.get("trace_id")
        run_id = approval.run_id or context.get("run_id")
        run = self.runs.get(run_id) if run_id else None
        if run is not None:
            run.approval_id = approval.id
            self._update_run_trace(run, state=RunState.REJECTED, error="approval rejected")
            self.audit.emit(
                trace_id or run.trace_id,
                "run.rejected",
                run_id=run.id,
                approval_id=approval.id,
            )
        return approval, (run.model_copy(deep=True) if run is not None else None)

    def refresh_approvals(self) -> list[Approval]:
        approvals = self.approvals.refresh_expiry()
        for approval in approvals:
            if approval.status == "expired":
                context = self.approvals.context_for(approval.id)
                trace_id = context.get("trace_id")
                run_id = approval.run_id or context.get("run_id")
                run = self.runs.get(run_id) if run_id else None
                if run is not None and run.state == RunState.AWAITING_APPROVAL:
                    run.approval_id = approval.id
                    self._update_run_trace(run, state=RunState.EXPIRED, error="approval expired")
                    self.audit.emit(
                        trace_id or run.trace_id,
                        "run.expired",
                        run_id=run.id,
                        approval_id=approval.id,
                    )
        return approvals

    def list_approvals(self) -> list[Approval]:
        return self.refresh_approvals()

    def get_approval(self, approval_id: str) -> Approval | None:
        self.refresh_approvals()
        return self.approvals.find(approval_id)

    def get_model_config(self) -> dict[str, Any]:
        return public_model_config(self.model_config)

    def change_model_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.model_config = update_model_config(self.model_config, payload)
        if hasattr(self.orchestrator, "model_config"):
            self.orchestrator.model_config = self.model_config
        self.audit.emit(
            "workspace",
            "model.config.updated",
            provider=self.model_config["provider"],
            model=self.model_config["model"],
            version=self.model_config["version"],
            api_key_set=bool(self.model_config.get("api_key")),
        )
        return self.get_model_config()

    def recover_interrupted(self) -> None:
        """Mark runs interrupted by a process restart so the user can retry them."""

        for run in self.runs.values():
            if run.state != RunState.RUNNING:
                continue
            run.state = RunState.FAILED
            run.error = "interrupted by restart"
            run.finished_at = ensure_utc(self._now())
            trace = self.trace_store.get(run.trace_id)
            if trace is not None:
                trace.update(
                    {
                        "state": RunState.FAILED.value,
                        "error": run.error,
                        "finished_at": run.finished_at.isoformat(),
                    }
                )
                self.trace_store.save(run.trace_id, trace)
            self.audit.emit(
                run.trace_id,
                "run.interrupted",
                run_id=run.id,
                spec_id=run.spec_id,
                spec_version=run.spec_version,
                error=run.error,
            )




_runtime: Runtime | None = None
_runtime_lock = threading.Lock()


def get_runtime() -> Runtime:
    global _runtime
    if _runtime is None:
        with _runtime_lock:
            if _runtime is None:
                _runtime = Runtime()
    return _runtime


def set_runtime(runtime: Runtime | None) -> None:
    global _runtime
    _runtime = runtime


def reset_runtime() -> None:
    set_runtime(None)


__all__ = [
    "ApprovalNotFoundError",
    "ApprovalStateError",
    "DuplicateRunError",
    "Runtime",
    "SpecNotFoundError",
    "SpecNotPublishedError",
    "get_runtime",
    "reset_runtime",
    "set_runtime",
]
