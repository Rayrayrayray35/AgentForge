from __future__ import annotations

import copy
import threading
from datetime import UTC, datetime
from typing import Any


class AuditLogger:
    """Append-only event sink interface.

    Production implementation writes to PostgreSQL/object storage. The
    in-memory implementation keeps the event shape and trace ID explicit and
    never exposes mutable references to stored events.
    """

    def __init__(self) -> None:
        self._events: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def emit(self, trace_id: str, event: str, **fields: Any) -> dict[str, Any]:
        entry = {
            "trace_id": trace_id,
            "event": event,
            "at": datetime.now(UTC).isoformat(),
            **fields,
        }
        with self._lock:
            self._events.append(copy.deepcopy(entry))
        return copy.deepcopy(entry)

    def events_for(self, trace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(item) for item in self._events if item["trace_id"] == trace_id]

    def all_events(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._events)

    def count(self) -> int:
        with self._lock:
            return len(self._events)


class CostLedger:
    """Append-only per-run cost ledger."""

    def __init__(self) -> None:
        self._entries: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def record(
        self,
        trace_id: str,
        *,
        category: str,
        amount_usd: float,
        tool: str | None = None,
        spec_version: int | None = None,
        **metadata: Any,
    ) -> dict[str, Any]:
        if amount_usd < 0:
            raise ValueError("cost entries cannot be negative")
        entry = {
            "trace_id": trace_id,
            "category": category,
            "amount_usd": round(float(amount_usd), 6),
            "tool": tool,
            "spec_version": spec_version,
            "at": datetime.now(UTC).isoformat(),
            **metadata,
        }
        with self._lock:
            self._entries.append(copy.deepcopy(entry))
        return copy.deepcopy(entry)

    def entries_for(self, trace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(item) for item in self._entries if item["trace_id"] == trace_id]

    def total_for(self, trace_id: str) -> float:
        with self._lock:
            total = sum(
                float(item["amount_usd"]) for item in self._entries if item["trace_id"] == trace_id
            )
        return round(total, 6)

    def all_entries(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._entries)


class TraceStore:
    """Stores one trace document per run, keyed by trace ID.

    Traces are replaced only through explicit state transitions (for example
    awaiting_approval -> delivered); the append-only history of every
    transition lives in :class:`AuditLogger`.
    """

    def __init__(self) -> None:
        self._traces: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def save(self, trace_id: str, trace: dict[str, Any]) -> dict[str, Any]:
        payload = copy.deepcopy(trace)
        with self._lock:
            self._traces[trace_id] = payload
        return copy.deepcopy(payload)

    def get(self, trace_id: str) -> dict[str, Any] | None:
        with self._lock:
            trace = self._traces.get(trace_id)
            return copy.deepcopy(trace) if trace is not None else None

    def update(self, trace_id: str, **fields: Any) -> dict[str, Any] | None:
        with self._lock:
            trace = self._traces.get(trace_id)
            if trace is None:
                return None
            trace.update(copy.deepcopy(fields))
            return copy.deepcopy(trace)
