from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


class AuditLogger:
    """Append-only event sink interface.

    Production implementation writes to PostgreSQL/object storage. The
    skeleton keeps the event shape and trace ID explicit.
    """

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def emit(self, trace_id: str, event: str, **fields: Any) -> None:
        self.events.append(
            {
                "trace_id": trace_id,
                "event": event,
                "at": datetime.now(timezone.utc).isoformat(),
                **fields,
            }
        )
