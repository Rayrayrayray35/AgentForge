from __future__ import annotations

from datetime import datetime, timezone


MAX_STEPS = 8
MAX_TOOL_CALLS = 6
MAX_RETRIES = 2
MAX_SECONDS = 180


class RunBudget:
    """Small, explicit budget object used by RunOrchestrator."""

    def __init__(self) -> None:
        self.steps = 0
        self.tool_calls = 0
        self.retries = 0
        self.started_at = datetime.now(timezone.utc)

    def can_step(self) -> bool:
        elapsed = (datetime.now(timezone.utc) - self.started_at).total_seconds()
        return (
            self.steps < MAX_STEPS
            and self.tool_calls < MAX_TOOL_CALLS
            and self.retries < MAX_RETRIES
            and elapsed < MAX_SECONDS
        )


class RunOrchestrator:
    """Bounded plan -> act -> observe loop skeleton.

    The implementation is owned by the runtime workstream. Keep this file
    small; policy and approval checks are separate components by design.
    """

    def run(self, spec_id: str, spec_version: int, trace_id: str) -> dict[str, object]:
        budget = RunBudget()
        # TODO(runtime): load pinned spec, call tools through ToolGateway,
        # run diff, summarise, and hand off to PolicyEngine.
        return {
            "spec_id": spec_id,
            "spec_version": spec_version,
            "trace_id": trace_id,
            "state": "awaiting_approval",
            "steps": budget.steps,
            "tool_calls": budget.tool_calls,
        }
