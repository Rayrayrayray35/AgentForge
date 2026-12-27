from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from app.models.schemas import RunState, ToolName
from app.services.audit import AuditLogger, CostLedger, TraceStore
from app.services.clock import ensure_utc, utcnow
from app.services.delivery import ApprovalService, DeliveryService
from app.services.model_client import ModelAPIError, ModelClient
from app.services.policy import MAX_RUN_COST_USD, PolicyEngine
from app.tools.errors import (
    ToolError,
    ToolExecutionError,
    ToolRateLimitError,
    ToolSecurityError,
    ToolTimeoutError,
    ToolValidationError,
)
from app.tools.gateway import TOOL_COSTS_USD, ToolGateway

MAX_STEPS = 8
MAX_TOOL_CALLS = 6
MAX_RETRIES = 2
MAX_SECONDS = 180
MAX_COST_USD = MAX_RUN_COST_USD


class BudgetExceededError(Exception):
    """A bounded-loop budget was exhausted; carries the resulting run state."""

    def __init__(self, reason: str, state: RunState = RunState.BUDGET_STOPPED) -> None:
        super().__init__(reason)
        self.reason = reason
        self.state = state


class RunBudget:
    """Explicit per-run budget: steps, tool calls, retries, time and cost."""

    def __init__(
        self,
        *,
        max_steps: int = MAX_STEPS,
        max_tool_calls: int = MAX_TOOL_CALLS,
        max_retries: int = MAX_RETRIES,
        max_seconds: float = MAX_SECONDS,
        max_cost_usd: float = MAX_COST_USD,
        now: Callable[[], datetime] | None = None,
        started_at: datetime | None = None,
    ) -> None:
        self.steps = 0
        self.tool_calls = 0
        self.retries = 0
        self.cost_usd = 0.0
        self.max_steps = max_steps
        self.max_tool_calls = max_tool_calls
        self.max_retries = max_retries
        self.max_seconds = max_seconds
        self.max_cost_usd = max_cost_usd
        self._now = now or utcnow
        self.started_at = ensure_utc(started_at or self._now())

    def elapsed_seconds(self) -> float:
        return max(0.0, (ensure_utc(self._now()) - self.started_at).total_seconds())

    def check_deadline(self) -> None:
        if self.elapsed_seconds() >= self.max_seconds:
            raise BudgetExceededError("time budget exceeded", RunState.FAILED)

    def can_step(self) -> bool:
        return (
            self.steps < self.max_steps
            and self.cost_usd <= self.max_cost_usd
            and self.elapsed_seconds() < self.max_seconds
        )

    def can_call_tool(self) -> bool:
        return self.tool_calls < self.max_tool_calls and self.can_step()

    def can_retry(self) -> bool:
        return self.retries < self.max_retries and self.elapsed_seconds() < self.max_seconds

    def charge_step(self) -> None:
        if self.steps >= self.max_steps:
            raise BudgetExceededError("step budget exceeded", RunState.BUDGET_STOPPED)
        self.check_deadline()
        self.steps += 1

    def charge_tool_call(self) -> None:
        if self.tool_calls >= self.max_tool_calls:
            raise BudgetExceededError("tool call budget exceeded", RunState.BUDGET_STOPPED)
        self.check_deadline()
        self.tool_calls += 1

    def charge_retry(self) -> None:
        if self.retries >= self.max_retries:
            raise BudgetExceededError("retry budget exceeded", RunState.FAILED)
        self.check_deadline()
        self.retries += 1

    def ensure_cost(self, additional_usd: float) -> None:
        if additional_usd < 0:
            raise ValueError("cost cannot be negative")
        if self.cost_usd + additional_usd > self.max_cost_usd + 1e-9:
            raise BudgetExceededError(
                f"cost budget exceeded: ${self.cost_usd + additional_usd:.4f} > "
                f"${self.max_cost_usd:.4f}",
                RunState.BUDGET_STOPPED,
            )

    def charge_cost(self, amount_usd: float) -> None:
        if amount_usd < 0:
            raise ValueError("cost cannot be negative")
        self.cost_usd = round(self.cost_usd + amount_usd, 6)
        if self.cost_usd > self.max_cost_usd + 1e-9:
            raise BudgetExceededError(
                f"cost budget exceeded: ${self.cost_usd:.4f} > ${self.max_cost_usd:.4f}",
                RunState.BUDGET_STOPPED,
            )

    def snapshot(self) -> dict[str, Any]:
        return {
            "steps": self.steps,
            "tool_calls": self.tool_calls,
            "retries": self.retries,
            "cost_usd": self.cost_usd,
            "max_steps": self.max_steps,
            "max_tool_calls": self.max_tool_calls,
            "max_retries": self.max_retries,
            "max_seconds": self.max_seconds,
            "max_cost_usd": self.max_cost_usd,
            "elapsed_seconds": round(self.elapsed_seconds(), 3),
        }


def _state_value(state: RunState | str) -> str:
    return state.value if isinstance(state, RunState) else str(state)


def _spec_status_value(spec: Any) -> str | None:
    status = getattr(spec, "status", None)
    if status is None:
        return None
    return str(getattr(status, "value", status)).lower()


def _collect_urls(value: Any, found: list[str]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("url", "uri") and isinstance(item, str) and item.startswith("https://"):
                if item not in found:
                    found.append(item)
            else:
                _collect_urls(item, found)
    elif isinstance(value, list):
        for item in value:
            _collect_urls(item, found)


class RunOrchestrator:
    """Bounded plan -> act -> observe loop with policy and approval gates.

    The orchestrator executes only tools declared by the pinned spec, never
    calls ``send_digest`` directly, and routes every outbound decision through
    the Policy Engine. Each run produces one trace document keyed by trace ID.
    """

    def __init__(
        self,
        *,
        gateway: ToolGateway | None = None,
        policy: PolicyEngine | None = None,
        approvals: ApprovalService | None = None,
        delivery: DeliveryService | None = None,
        audit: AuditLogger | None = None,
        cost_ledger: CostLedger | None = None,
        trace_store: TraceStore | None = None,
        spec_resolver: Callable[[str, int], Any] | None = None,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
        max_cost_usd: float = MAX_COST_USD,
        model_config: dict[str, str] | None = None,
        now: Callable[[], datetime] | None = None,
        retry_delay_seconds: float = 0.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._now = now or utcnow
        self.audit = audit or AuditLogger()
        self.cost_ledger = cost_ledger or CostLedger()
        self.trace_store = trace_store or TraceStore()
        self.gateway = gateway or ToolGateway(
            audit=self.audit,
            cost_ledger=self.cost_ledger,
            allowed_domains=allowed_domains,
            blocked_domains=blocked_domains,
            now=self._now,
        )
        self.policy = policy or PolicyEngine()
        self.approvals = approvals or ApprovalService(audit=self.audit, now=self._now)
        self.delivery = delivery or DeliveryService(
            gateway=self.gateway,
            policy=self.policy,
            approvals=self.approvals,
            audit=self.audit,
            cost_ledger=self.cost_ledger,
            trace_store=self.trace_store,
            now=self._now,
        )
        self.spec_resolver = spec_resolver
        self.allowed_domains = list(allowed_domains) if allowed_domains is not None else None
        self.blocked_domains = list(blocked_domains) if blocked_domains is not None else None
        self.max_cost_usd = max_cost_usd
        self.model_config = dict(model_config or {})
        self.retry_delay_seconds = retry_delay_seconds
        self._sleep = sleep
        self._snapshots: dict[str, str] = {}

    def _resolve_spec(self, spec_or_id: Any, spec_version: int | None) -> tuple[Any, str, int]:
        if hasattr(spec_or_id, "tools") and hasattr(spec_or_id, "id"):
            spec = spec_or_id
            spec_id = str(spec.id)
            actual_version = int(getattr(spec, "version", 1))
            if spec_version is not None and int(spec_version) != actual_version:
                raise ValueError(
                    f"spec version mismatch: requested {spec_version}, got {actual_version}"
                )
            return spec, spec_id, actual_version
        spec_id = str(spec_or_id)
        version = int(spec_version or 1)
        if self.spec_resolver is None:
            return None, spec_id, version
        spec = self.spec_resolver(spec_id, version)
        if spec is not None:
            actual_version = int(getattr(spec, "version", version))
            if actual_version != version:
                raise ValueError(
                    f"spec version mismatch: requested {version}, got {actual_version}"
                )
        return spec, spec_id, version

    def _call_tool_with_retries(
        self,
        tool: ToolName,
        args: dict[str, Any],
        *,
        trace_id: str,
        budget: RunBudget,
        allowed_domains: list[str] | None,
        blocked_domains: list[str] | None,
        spec_version: int,
    ) -> dict[str, Any]:
        budget.charge_step()
        while True:
            budget.check_deadline()
            budget.charge_tool_call()
            budget.ensure_cost(TOOL_COSTS_USD.get(tool, 0.0))
            try:
                result = self.gateway.call(
                    tool,
                    args,
                    trace_id=trace_id,
                    allowed_domains=allowed_domains,
                    blocked_domains=blocked_domains,
                    spec_version=spec_version,
                )
                budget.charge_cost(float(result.get("cost_usd", 0.0)))
                return result
            except (ToolExecutionError, ToolTimeoutError) as exc:
                transient = isinstance(exc, ToolTimeoutError) or getattr(exc, "transient", False)
                if not transient:
                    raise
                if not budget.can_retry():
                    raise BudgetExceededError(
                        f"retry budget exceeded: {exc}", RunState.FAILED
                    ) from exc
                budget.charge_retry()
                self.audit.emit(
                    trace_id,
                    "tool.retry",
                    tool=tool.value,
                    retries=budget.retries,
                    error=str(exc),
                )
                if self.retry_delay_seconds > 0:
                    self._sleep(self.retry_delay_seconds)

    def _default_url(self, allowed_domains: list[str] | None, path: str = "/") -> str:
        domains = allowed_domains if allowed_domains is not None else self.allowed_domains
        if domains:
            pattern = domains[0].strip().lower().rstrip(".")
            pattern = pattern.removeprefix("*.")
            if pattern:
                return f"https://{pattern}{path}"
        return f"https://example.com{path}"

    def _build_tool_args(
        self,
        tool: ToolName,
        *,
        spec_id: str,
        spec_version: int,
        name: str,
        prompt: str,
        observations: list[dict[str, Any]],
        search_urls: list[str],
        previous_snapshot: Any,
        allowed_domains: list[str] | None,
    ) -> dict[str, Any]:
        if tool == ToolName.SEARCH_WEB:
            first_line = (prompt.strip().splitlines()[0] if prompt.strip() else name)[:200]
            return {"query": first_line or name or "briefing", "max_results": 3}
        if tool == ToolName.FETCH_PAGE:
            url = search_urls[0] if search_urls else self._default_url(allowed_domains)
            return {"url": url, "max_bytes": 100_000}
        if tool == ToolName.READ_FEED:
            url = search_urls[0] if search_urls else self._default_url(allowed_domains, "/feed.xml")
            return {"url": url, "limit": 3}
        if tool == ToolName.PARSE_DOCUMENT:
            document_ref = search_urls[0] if search_urls else f"document:v{spec_version}"
            return {"document_ref": document_ref, "content_type": "text/plain"}
        if tool == ToolName.DIFF_SNAPSHOT:
            if previous_snapshot is not None:
                previous = previous_snapshot
            else:
                previous = self._snapshots.get(spec_id, "")
            if not isinstance(previous, str):
                previous = json.dumps(previous, sort_keys=True, ensure_ascii=False, default=str)
            current = json.dumps(observations, sort_keys=True, ensure_ascii=False, default=str)
            return {"previous": previous, "current": current, "source_id": spec_id}
        raise ValueError(f"tool cannot be planned directly: {tool.value}")

    def _synthesize_with_model(
        self,
        *,
        name: str,
        prompt: str,
        observations: list[dict[str, Any]],
        sources: list[str],
        cost_usd: float,
        spec_version: int,
    ) -> str | None:
        if not self.model_config.get("api_key"):
            return None
        try:
            client = ModelClient(self.model_config)
            response = client.chat(
                [
                    {
                        "role": "system",
                        "content": (
                            "You write a concise recurring briefing. Use ONLY the supplied observations. "
                            "Do not invent facts or sources. Output Markdown with: title, Highlights, Sources, "
                            "Cost (estimated tool cost), and Spec version. If evidence is missing, say so plainly."
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "name": name,
                                "request": prompt,
                                "observations": observations,
                                "sources": sources[:10],
                                "estimated_tool_cost_usd": cost_usd,
                                "spec_version": spec_version,
                            },
                            ensure_ascii=False,
                            default=str,
                        )[:20000],
                    },
                ],
                temperature=0.2,
                max_tokens=1800,
            )
            return response.content.strip() or None
        except (ModelAPIError, OSError, ValueError):
            return None

    def _synthesize_digest(
        self,
        *,
        name: str,
        prompt: str,
        spec_id: str,
        spec_version: int,
        observations: list[dict[str, Any]],
        sources: list[str],
        cost_usd: float,
    ) -> str:
        lines = [f"# {name or spec_id}", "", prompt.strip() or "Recurring briefing.", "", "## Highlights"]
        if not observations:
            lines.append("- No tool observations were produced.")
        for item in observations:
            tool = item["tool"]
            observation = item["observation"]
            if tool == ToolName.SEARCH_WEB.value and isinstance(observation, dict):
                for result in (observation.get("results") or [])[:3]:
                    if isinstance(result, dict):
                        lines.append(
                            f"- {result.get('title', 'Result')}: {result.get('snippet', '')} "
                            f"({result.get('url', '')})"
                        )
            elif tool == ToolName.FETCH_PAGE.value and isinstance(observation, dict):
                lines.append(
                    f"- Fetched {observation.get('title', observation.get('url', 'page'))}: "
                    f"{str(observation.get('text', ''))[:300]}"
                )
            elif tool == ToolName.READ_FEED.value and isinstance(observation, dict):
                for entry in (observation.get("entries") or [])[:3]:
                    if isinstance(entry, dict):
                        lines.append(
                            f"- {entry.get('title', 'Entry')}: {entry.get('summary', '')} "
                            f"({entry.get('url', '')})"
                        )
            elif tool == ToolName.PARSE_DOCUMENT.value and isinstance(observation, dict):
                lines.append(
                    f"- Document {observation.get('document_ref', '')}: "
                    f"{str(observation.get('text', ''))[:300]}"
                )
            elif tool == ToolName.DIFF_SNAPSHOT.value and isinstance(observation, dict):
                lines.append(
                    f"- Snapshot changed: {bool(observation.get('changed'))} "
                    f"(+{len(observation.get('added') or [])}/-{len(observation.get('removed') or [])})"
                )
            else:
                lines.append(f"- {tool}: {json.dumps(observation, sort_keys=True, default=str)[:300]}")
        lines.extend(["", "## Sources"])
        if sources:
            lines.extend(f"- {url}" for url in sources[:10])
        else:
            lines.append("- None")
        lines.extend(
            [
                "",
                "## Cost",
                f"Estimated tool cost: ${cost_usd:.4f}",
                "",
                f"Spec version: v{spec_version}",
            ]
        )
        model_digest = self._synthesize_with_model(
            name=name,
            prompt=prompt,
            observations=observations,
            sources=sources,
            cost_usd=cost_usd,
            spec_version=spec_version,
        )
        if model_digest:
            return model_digest
        return "\n".join(lines).strip() + "\n"

    def _finalize(
        self,
        trace: dict[str, Any],
        *,
        state: RunState,
        budget: RunBudget,
        trace_id: str,
        approval_id: str | None = None,
    ) -> dict[str, Any]:
        trace["state"] = _state_value(state)
        trace["steps"] = budget.steps
        trace["budget"] = budget.snapshot()
        trace["tool_calls"] = self.gateway.calls_for(trace_id)
        trace["tool_call_count"] = len(trace["tool_calls"])
        ledger_cost = self.cost_ledger.total_for(trace_id)
        trace["cost_usd"] = round(
            max(ledger_cost, budget.cost_usd) if ledger_cost <= 0 else ledger_cost, 6
        )
        trace["cost_entries"] = self.cost_ledger.entries_for(trace_id)
        if approval_id is not None:
            approval = self.approvals.find(approval_id)
            if approval is not None:
                trace["approval"] = approval.model_dump(mode="json")
        trace["finished_at"] = (None if state == RunState.AWAITING_APPROVAL
                                else ensure_utc(self._now()).isoformat())
        self.trace_store.save(trace_id, trace)
        self.audit.emit(
            trace_id,
            "run.paused" if state == RunState.AWAITING_APPROVAL else "run.finished",
            run_id=trace.get("run_id"),
            spec_id=trace.get("spec_id"),
            spec_version=trace.get("spec_version"),
            state=trace["state"],
            steps=budget.steps,
            tool_calls=trace["tool_call_count"],
            cost_usd=trace["cost_usd"],
            approval_id=approval_id,
            error=trace.get("error"),
        )
        return {
            "spec_id": trace["spec_id"],
            "spec_version": trace["spec_version"],
            "trace_id": trace_id,
            "run_id": trace.get("run_id"),
            "state": trace["state"],
            "steps": budget.steps,
            "tool_calls": trace["tool_call_count"],
            "cost_usd": trace["cost_usd"],
            "approval": trace.get("approval"),
            "approval_id": approval_id,
            "policy": trace.get("policy"),
            "trace": trace,
            "error": trace.get("error"),
            "digest_preview": trace.get("digest_preview"),
        }

    def run(
        self,
        spec_id: str | Any,
        spec_version: int | None = None,
        trace_id: str | None = None,
        *,
        run_id: str | None = None,
        recipient: str = "owner",
        owner_only: bool = True,
        recipients: list[str] | None = None,
        subject: str | None = None,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
        source_domains: list[str] | None = None,
        prior_clean_runs: int | None = 0,
        degraded: bool = False,
        max_cost_usd: float | None = None,
        budget: RunBudget | None = None,
        scheduled_at: datetime | None = None,
        previous_snapshot: Any = None,
    ) -> dict[str, Any]:
        trace_id = trace_id or str(uuid4())
        run_id = run_id or str(uuid4())
        started_at = ensure_utc(self._now())
        budget = budget or RunBudget(
            now=self._now,
            max_cost_usd=self.max_cost_usd if max_cost_usd is None else max_cost_usd,
        )
        if max_cost_usd is not None:
            budget.max_cost_usd = max_cost_usd

        try:
            spec, resolved_id, resolved_version = self._resolve_spec(spec_id, spec_version)
            spec_error: str | None = None
            if spec is None:
                spec_error = f"spec not found: {spec_id} v{spec_version or 1}"
        except ValueError as exc:
            spec, resolved_id, resolved_version = None, str(spec_id), int(spec_version or 1)
            spec_error = str(exc)

        trace: dict[str, Any] = {
            "trace_id": trace_id,
            "run_id": run_id,
            "spec_id": resolved_id,
            "spec_version": resolved_version,
            "state": _state_value(RunState.RUNNING),
            "steps": 0,
            "tool_calls": [],
            "tool_call_count": 0,
            "cost_usd": 0.0,
            "cost_entries": [],
            "approval": None,
            "policy": None,
            "delivery": None,
            "digest_preview": None,
            "diff": None,
            "sources": [],
            "error": None,
            "started_at": started_at.isoformat(),
            "scheduled_at": ensure_utc(scheduled_at).isoformat() if scheduled_at else None,
            "finished_at": None,
        }

        if spec_error is None and spec is not None:
            status = _spec_status_value(spec)
            if status is not None and status not in ("validated", "published"):
                spec_error = f"spec is not published (status={status})"
        if spec_error is not None or spec is None:
            trace["error"] = spec_error or "spec not found"
            self.audit.emit(trace_id, "run.failed", reason=trace["error"], spec_id=resolved_id)
            return self._finalize(
                trace, state=RunState.FAILED, budget=budget, trace_id=trace_id
            )

        name = str(getattr(spec, "name", resolved_id))
        prompt = str(getattr(spec, "prompt", ""))
        autonomy_level = int(getattr(spec, "autonomy_level", 1))
        declared_tools: list[ToolName] = []
        for item in list(getattr(spec, "tools", []) or []):
            declared_tools.append(item if isinstance(item, ToolName) else ToolName(str(item)))
        effective_allowed = (
            list(allowed_domains) if allowed_domains is not None else self.allowed_domains
        )
        effective_blocked = (
            list(blocked_domains) if blocked_domains is not None else self.blocked_domains
        )
        has_send_digest = ToolName.SEND_DIGEST in declared_tools

        self.gateway.begin_run(trace_id)
        self.audit.emit(
            trace_id,
            "run.started",
            run_id=run_id,
            spec_id=resolved_id,
            spec_version=resolved_version,
            tools=[tool.value for tool in declared_tools],
        )

        estimated_cost = sum(
            TOOL_COSTS_USD.get(tool, 0.0) for tool in declared_tools
        )
        if estimated_cost > budget.max_cost_usd + 1e-9:
            trace["error"] = (
                f"cost budget exceeded: estimated ${estimated_cost:.4f} > "
                f"${budget.max_cost_usd:.4f}"
            )
            self.audit.emit(
                trace_id,
                "run.budget_stopped",
                reason=trace["error"],
                spec_id=resolved_id,
                spec_version=resolved_version,
            )
            return self._finalize(
                trace, state=RunState.BUDGET_STOPPED, budget=budget, trace_id=trace_id
            )

        observations: list[dict[str, Any]] = []
        search_urls: list[str] = []
        degraded_run = bool(degraded)
        try:
            for tool in declared_tools:
                if tool == ToolName.SEND_DIGEST:
                    continue
                args = self._build_tool_args(
                    tool,
                    spec_id=resolved_id,
                    spec_version=resolved_version,
                    name=name,
                    prompt=prompt,
                    observations=observations,
                    search_urls=search_urls,
                    previous_snapshot=previous_snapshot,
                    allowed_domains=effective_allowed,
                )
                result = self._call_tool_with_retries(
                    tool,
                    args,
                    trace_id=trace_id,
                    budget=budget,
                    allowed_domains=effective_allowed,
                    blocked_domains=effective_blocked,
                    spec_version=resolved_version,
                )
                observation = result.get("observation")
                observations.append({"tool": tool.value, "observation": observation})
                if tool == ToolName.SEARCH_WEB and isinstance(observation, dict):
                    for item in observation.get("results") or []:
                        if (
                            isinstance(item, dict)
                            and isinstance(item.get("url"), str)
                            and item["url"] not in search_urls
                        ):
                            search_urls.append(item["url"])
                if tool == ToolName.DIFF_SNAPSHOT and isinstance(observation, dict):
                    trace["diff"] = {
                        "changed": observation.get("changed"),
                        "added": observation.get("added"),
                        "removed": observation.get("removed"),
                        "previous_sha256": observation.get("previous_sha256"),
                        "current_sha256": observation.get("current_sha256"),
                    }
                    self._snapshots[resolved_id] = args["current"]
        except BudgetExceededError as exc:
            trace["error"] = exc.reason
            event = (
                "run.budget_stopped"
                if exc.state == RunState.BUDGET_STOPPED
                else "run.failed"
            )
            self.audit.emit(trace_id, event, reason=exc.reason, spec_id=resolved_id)
            return self._finalize(trace, state=exc.state, budget=budget, trace_id=trace_id)
        except ToolSecurityError as exc:
            # Hostile URLs are dropped as a security event; the run degrades
            # to approval-required rather than silently continuing as clean.
            degraded_run = True
            self.audit.emit(
                trace_id,
                "run.degraded",
                reason=str(exc),
                spec_id=resolved_id,
                spec_version=resolved_version,
            )
        except ToolRateLimitError as exc:
            trace["error"] = str(exc)
            self.audit.emit(trace_id, "run.budget_stopped", reason=trace["error"])
            return self._finalize(
                trace, state=RunState.BUDGET_STOPPED, budget=budget, trace_id=trace_id
            )
        except (ToolValidationError, ToolExecutionError, ToolTimeoutError, ToolError) as exc:
            trace["error"] = str(exc)
            self.audit.emit(trace_id, "run.failed", reason=trace["error"], spec_id=resolved_id)
            return self._finalize(trace, state=RunState.FAILED, budget=budget, trace_id=trace_id)

        if not has_send_digest:
            trace["error"] = "spec does not declare send_digest"
            self.audit.emit(trace_id, "run.failed", reason=trace["error"], spec_id=resolved_id)
            return self._finalize(trace, state=RunState.FAILED, budget=budget, trace_id=trace_id)

        try:
            budget.charge_step()
        except BudgetExceededError as exc:
            trace["error"] = exc.reason
            self.audit.emit(trace_id, "run.budget_stopped", reason=exc.reason)
            return self._finalize(trace, state=exc.state, budget=budget, trace_id=trace_id)

        sources: list[str] = []
        for item in observations:
            _collect_urls(item.get("observation"), sources)
        for url in search_urls:
            if url not in sources:
                sources.append(url)
        source_domain_set = set(source_domains or [])
        for url in sources:
            try:
                host = (urlsplit(url).hostname or "").lower().rstrip(".")
            except ValueError:
                continue
            if host:
                source_domain_set.add(host)

        digest = self._synthesize_digest(
            name=name,
            prompt=prompt,
            spec_id=resolved_id,
            spec_version=resolved_version,
            observations=observations,
            sources=sources,
            cost_usd=budget.cost_usd,
        )
        outbound_cost = round(
            budget.cost_usd + TOOL_COSTS_USD[ToolName.SEND_DIGEST], 6
        )
        decision = self.policy.check(
            autonomy_level=autonomy_level,
            recipient=recipient,
            owner_only=owner_only,
            blocked_domains=effective_blocked,
            content=digest,
            source_domains=sorted(source_domain_set),
            estimated_cost_usd=outbound_cost,
            max_cost_usd=budget.max_cost_usd,
            degraded=degraded_run,
            prior_clean_runs=prior_clean_runs,
        )
        policy_trace = decision.to_dict()
        if policy_trace.get("masked_content"):
            policy_trace["masked_content"] = str(policy_trace["masked_content"])[:2000]
        trace["policy"] = policy_trace
        trace["sources"] = sources
        preview_source = decision.masked_content if decision.masked_content is not None else digest
        trace["digest_preview"] = preview_source
        trace["degraded"] = degraded_run
        trace["prior_clean_runs"] = prior_clean_runs
        self.audit.emit(
            trace_id,
            "policy.evaluated",
            allowed=decision.allowed,
            requires_approval=decision.requires_approval,
            reason=decision.reason,
            violations=decision.violations,
            pii_detected=decision.pii_detected,
            spec_id=resolved_id,
            spec_version=resolved_version,
        )

        if not decision.allowed:
            trace["error"] = decision.reason
            self.audit.emit(trace_id, "policy.denied", reason=decision.reason)
            return self._finalize(trace, state=RunState.FAILED, budget=budget, trace_id=trace_id)

        approval_context = {
            "trace_id": trace_id,
            "run_id": run_id,
            "spec_id": resolved_id,
            "spec_version": resolved_version,
            "digest": digest,
            "recipient": recipient,
            "recipients": recipients or [recipient],
            "autonomy_level": autonomy_level,
            "owner_only": owner_only,
            "allowed_domains": effective_allowed,
            "blocked_domains": effective_blocked,
            "source_domains": sorted(source_domain_set),
            "cost_usd": budget.cost_usd,
            "estimated_total_cost_usd": outbound_cost,
            "max_cost_usd": budget.max_cost_usd,
            "degraded": degraded_run,
            "prior_clean_runs": prior_clean_runs,
            "subject": subject or f"{name} digest",
        }
        approval = self.approvals.create(
            run_id=run_id,
            preview=preview_source,
            recipient=recipient,
            policy_reason=decision.reason,
            context=approval_context,
        )
        trace["approval"] = approval.model_dump(mode="json")

        if decision.requires_approval:
            self.audit.emit(
                trace_id,
                "run.awaiting_approval",
                approval_id=approval.id,
                reason=decision.reason,
                spec_id=resolved_id,
                spec_version=resolved_version,
            )
            return self._finalize(
                trace,
                state=RunState.AWAITING_APPROVAL,
                budget=budget,
                trace_id=trace_id,
                approval_id=approval.id,
            )

        # L2 owner-only auto path: still explicit approval record + delivery
        # through the same Policy Engine and Tool Gateway send_digest gate.
        self.approvals.auto_approve(approval.id, reason=decision.reason)
        delivery_result = self.delivery.deliver(approval.id)
        trace["delivery"] = delivery_result.to_dict()
        if delivery_result.success:
            try:
                budget.charge_cost(TOOL_COSTS_USD[ToolName.SEND_DIGEST])
            except BudgetExceededError:
                pass
            trace["error"] = None
            return self._finalize(
                trace,
                state=RunState.DELIVERED,
                budget=budget,
                trace_id=trace_id,
                approval_id=approval.id,
            )
        trace["error"] = delivery_result.error or "delivery failed"
        state = (
            RunState.DELIVERY_FAILED
            if delivery_result.status == "delivery_failed"
            else RunState.FAILED
        )
        return self._finalize(
            trace,
            state=state,
            budget=budget,
            trace_id=trace_id,
            approval_id=approval.id,
        )
