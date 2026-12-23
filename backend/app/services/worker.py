from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

from app.models.schemas import Run, RunState
from app.services.budget import monthly
from app.services.clock import ensure_utc, utcnow

TERMINAL_STATES = {
    RunState.CANCELLED,
    RunState.DELIVERED,
    RunState.REJECTED,
    RunState.EXPIRED,
    RunState.DELIVERY_FAILED,
    RunState.FAILED,
    RunState.BUDGET_STOPPED,
}


class RunWorker:
    """Dequeues one scheduled/manual message and runs the orchestrator."""

    def __init__(
        self,
        *,
        queue: Any,
        orchestrator: Any,
        run_store: dict[str, Run] | None = None,
        spec_resolver: Callable[[str, int], Any] | None = None,
        audit: Any | None = None,
        now: Callable[[], datetime] | None = None,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
        run_kwargs: dict[str, Any] | None = None,
    ) -> None:
        self.queue = queue
        self.orchestrator = orchestrator
        self.run_store = run_store if run_store is not None else {}
        self.spec_resolver = spec_resolver or getattr(orchestrator, "spec_resolver", None)
        self.audit = audit
        self._now = now or utcnow
        self.allowed_domains = allowed_domains
        self.blocked_domains = blocked_domains
        self.run_kwargs = dict(run_kwargs or {})

    def _audit(self, trace_id: str, event: str, **fields: Any) -> None:
        if self.audit is not None and trace_id:
            self.audit.emit(trace_id, event, **fields)

    def process_once(self) -> Run | None:
        message = self.queue.dequeue()
        if message is None:
            return None

        run_id = message.run_id or str(uuid.uuid4())
        existing = self.run_store.get(run_id)
        if existing is not None:
            run = existing
            run.trace_id = message.trace_id
            run.scheduled_at = message.scheduled_at
        else:
            run = Run(
                id=run_id,
                spec_id=message.spec_id,
                spec_version=message.spec_version,
                state=RunState.QUEUED,
                scheduled_at=message.scheduled_at,
                trace_id=message.trace_id,
            )
        run.state = RunState.RUNNING
        run.started_at = ensure_utc(self._now())
        self.run_store[run.id] = run
        self._audit(
            message.trace_id,
            "worker.started",
            run_id=run.id,
            spec_id=message.spec_id,
            spec_version=message.spec_version,
            idempotency_key=message.idempotency_key,
        )

        spec = None
        if self.spec_resolver is not None:
            try:
                spec = self.spec_resolver(message.spec_id, message.spec_version)
            except Exception:  # noqa: BLE001 - resolver failures become run failures
                spec = None

        kwargs: dict[str, Any] = {
            "run_id": run.id,
            "scheduled_at": message.scheduled_at,
            **self.run_kwargs,
        }
        if self.allowed_domains is not None:
            kwargs.setdefault("allowed_domains", self.allowed_domains)
        if self.blocked_domains is not None:
            kwargs.setdefault("blocked_domains", self.blocked_domains)

        if spec is not None and hasattr(self.orchestrator, "trace_store"):
            clean = 0
            for previous in self.run_store.values():
                if (previous.spec_id != run.spec_id or previous.spec_version != run.spec_version
                        or previous.state != RunState.DELIVERED):
                    continue
                trace = self.orchestrator.trace_store.get(previous.trace_id)
                if (trace and not trace.get("degraded") and trace.get("policy")
                        and not trace["policy"].get("pii_detected")
                        and trace["policy"].get("allowed")
                        and (trace.get("delivery") or {}).get("status") == "sent"):
                    clean += 1
            kwargs["prior_clean_runs"] = clean
            budget = monthly(self.orchestrator, self.run_store, self._now())
            if budget["warning"]:
                self._audit(run.trace_id, "budget.warning", **budget)
            kwargs["max_cost_usd"] = min(self.orchestrator.max_cost_usd, budget["remaining"])
        try:
            if spec is not None:
                result = self.orchestrator.run(
                    spec, message.spec_version, message.trace_id, **kwargs
                )
            else:
                result = self.orchestrator.run(
                    message.spec_id, message.spec_version, message.trace_id, **kwargs
                )
        except Exception as exc:  # noqa: BLE001 - worker must record classified failure
            run.state = RunState.FAILED
            run.error = f"worker error: {exc}"
            run.finished_at = ensure_utc(self._now())
            self._audit(message.trace_id, "worker.failed", run_id=run.id, error=run.error)
            return run.model_copy(deep=True)

        state = RunState(str(result.get("state", RunState.FAILED.value)))
        run.state = state
        run.steps = int(result.get("steps", 0))
        run.tool_calls = int(result.get("tool_calls", 0))
        run.cost_usd = float(result.get("cost_usd", 0.0))
        run.approval_id = result.get("approval_id")
        run.error = result.get("error")
        if state in TERMINAL_STATES:
            run.finished_at = ensure_utc(self._now())
        self._audit(
            message.trace_id,
            "worker.finished",
            run_id=run.id,
            state=state.value,
            approval_id=run.approval_id,
            cost_usd=run.cost_usd,
        )
        return run.model_copy(deep=True)

    def drain(self, max_messages: int = 100) -> list[Run]:
        processed: list[Run] = []
        for _ in range(max_messages):
            run = self.process_once()
            if run is None:
                break
            processed.append(run)
        return processed
