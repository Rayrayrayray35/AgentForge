from __future__ import annotations

from datetime import datetime, timezone


class Scheduler:
    """Leader-elected scheduler skeleton.

    Production implementation uses a leader lock and Redis queue. The
    idempotency key is (agent_id, scheduled_slot).
    """

    def enqueue_due(self) -> list[str]:
        # TODO(runtime): select due specs, compute slots, enqueue once.
        return []

    @staticmethod
    def idempotency_key(agent_id: str, scheduled_at: datetime) -> str:
        slot = scheduled_at.astimezone(timezone.utc).strftime("%Y%m%dT%H%M")
        return f"{agent_id}:{slot}"
