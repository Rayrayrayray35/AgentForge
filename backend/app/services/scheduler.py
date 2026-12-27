from __future__ import annotations

import json
import threading
import uuid
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app.services.clock import ensure_utc, utcnow

LEADER_LOCK_TTL_SECONDS = 30


def _parse_cron_field(field_value: str, minimum: int, maximum: int) -> set[int]:
    values: set[int] = set()
    for part in field_value.split(","):
        part = part.strip()
        if not part:
            raise ValueError("empty cron field")
        step = 1
        if "/" in part:
            part, step_text = part.split("/", 1)
            step = int(step_text)
            if step <= 0:
                raise ValueError("cron step must be positive")
        if part == "*":
            start, end = minimum, maximum
        elif "-" in part:
            start_text, end_text = part.split("-", 1)
            start, end = int(start_text), int(end_text)
        else:
            start = end = int(part)
        if start < minimum or end > maximum or start > end:
            raise ValueError(f"cron value out of range: {field_value}")
        values.update(range(start, end + 1, step))
    return values


class CronSchedule:
    """Standard five-field cron schedule (minute hour day month weekday)."""

    def __init__(self, expression: str) -> None:
        fields = expression.split()
        if len(fields) != 5:
            raise ValueError("cron expression must have 5 fields")
        self.expression = expression
        self.minutes = _parse_cron_field(fields[0], 0, 59)
        self.hours = _parse_cron_field(fields[1], 0, 23)
        self.days = _parse_cron_field(fields[2], 1, 31)
        self.months = _parse_cron_field(fields[3], 1, 12)
        weekdays = _parse_cron_field(fields[4], 0, 7)
        self.weekdays = {0 if value == 7 else value for value in weekdays}
        self._dom_restricted = fields[2].strip() != "*"
        self._dow_restricted = fields[4].strip() != "*"

    def matches(self, when: datetime) -> bool:
        moment = ensure_utc(when)
        if moment.minute not in self.minutes:
            return False
        if moment.hour not in self.hours:
            return False
        if moment.month not in self.months:
            return False
        dom_match = moment.day in self.days
        cron_weekday = (moment.weekday() + 1) % 7
        dow_match = cron_weekday in self.weekdays
        if self._dom_restricted and self._dow_restricted:
            return dom_match or dow_match
        if self._dom_restricted:
            return dom_match
        if self._dow_restricted:
            return dow_match
        return True


    def upcoming(self, after: datetime, count: int = 3) -> list[datetime]:
        """Use matches() for date semantics and skip entire non-matching days."""
        after = ensure_utc(after)
        hours, minutes = sorted(self.hours), sorted(self.minutes)
        first = after.replace(hour=hours[0], minute=minutes[0], second=0, microsecond=0)
        result: list[datetime] = []
        # Three leap days can be 16 years away across a non-leap century.
        for offset in range(366 * 17):
            day = first + timedelta(days=offset)
            if not self.matches(day):
                continue
            for hour in hours:
                for minute in minutes:
                    instant = day.replace(hour=hour, minute=minute)
                    if instant > after:
                        result.append(instant)
                        if len(result) == count:
                            return result
        return result


def parse_cron(expression: str) -> CronSchedule:
    return CronSchedule(expression)


class InMemoryLeaderLock:
    def __init__(self, *, now: Callable[[], datetime] | None = None) -> None:
        self._now = now or utcnow
        self._lock = threading.Lock()
        self._owner: str | None = None
        self._expires_at: datetime | None = None
        self._token: str | None = None

    def acquire(self, owner: str = "leader", ttl_seconds: int = LEADER_LOCK_TTL_SECONDS) -> bool:
        now = ensure_utc(self._now())
        with self._lock:
            if self._owner is not None and self._expires_at is not None and self._expires_at > now:
                return False
            self._owner = owner
            self._token = str(uuid.uuid4())
            self._expires_at = now + timedelta(seconds=ttl_seconds)
            return True

    def release(self, owner: str = "leader") -> None:
        with self._lock:
            if self._owner == owner:
                self._owner = None
                self._token = None
                self._expires_at = None

    def is_held(self) -> bool:
        now = ensure_utc(self._now())
        with self._lock:
            return self._owner is not None and self._expires_at is not None and self._expires_at > now

    @property
    def owner(self) -> str | None:
        with self._lock:
            return self._owner


class RedisLeaderLock:
    """Leader lock backed by Redis SET NX EX with token-checked release."""

    _RELEASE_SCRIPT = """
    if redis.call('get', KEYS[1]) == ARGV[1] then
        return redis.call('del', KEYS[1])
    end
    return 0
    """

    def __init__(
        self,
        client: Any,
        *,
        key: str = "agentforge:scheduler:leader",
        token: str | None = None,
    ) -> None:
        self.client = client
        self.key = key
        self.token = token or str(uuid.uuid4())

    def acquire(self, owner: str = "leader", ttl_seconds: int = LEADER_LOCK_TTL_SECONDS) -> bool:
        acquired = self.client.set(self.key, self.token, nx=True, ex=ttl_seconds)
        return bool(acquired)

    def release(self, owner: str = "leader") -> None:
        eval_method = getattr(self.client, "eval", None)
        if callable(eval_method):
            eval_method(self._RELEASE_SCRIPT, 1, self.key, self.token)
            return
        current = self.client.get(self.key)
        if isinstance(current, bytes):
            current = current.decode("utf-8")
        if current == self.token:
            self.client.delete(self.key)


@dataclass(frozen=True)
class QueueMessage:
    idempotency_key: str
    spec_id: str
    spec_version: int
    trace_id: str
    run_id: str | None = None
    scheduled_at: datetime = field(default_factory=utcnow)
    created_at: datetime = field(default_factory=utcnow)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["scheduled_at"] = ensure_utc(self.scheduled_at).isoformat()
        payload["created_at"] = ensure_utc(self.created_at).isoformat()
        return payload

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> QueueMessage:
        return cls(
            idempotency_key=str(payload["idempotency_key"]),
            spec_id=str(payload["spec_id"]),
            spec_version=int(payload["spec_version"]),
            trace_id=str(payload["trace_id"]),
            run_id=payload.get("run_id"),
            scheduled_at=datetime.fromisoformat(payload["scheduled_at"]),
            created_at=datetime.fromisoformat(payload["created_at"]),
        )


class InMemoryQueue:
    """Thread-safe in-memory queue with idempotency-key deduplication."""

    def __init__(self) -> None:
        self._seen: set[str] = set()
        self._messages: deque[QueueMessage] = deque()
        self._lock = threading.Lock()

    def enqueue(self, message: QueueMessage) -> bool:
        with self._lock:
            if message.idempotency_key in self._seen:
                return False
            self._seen.add(message.idempotency_key)
            self._messages.append(message)
            return True

    def dequeue(self) -> QueueMessage | None:
        with self._lock:
            if not self._messages:
                return None
            return self._messages.popleft()

    def is_seen(self, idempotency_key: str) -> bool:
        with self._lock:
            return idempotency_key in self._seen

    def size(self) -> int:
        with self._lock:
            return len(self._messages)


class RedisQueue:
    """Redis queue: SET NX for dedupe, LPUSH/RPOP for FIFO messages."""

    def __init__(
        self,
        client: Any,
        *,
        list_key: str = "agentforge:queue:messages",
        seen_prefix: str = "agentforge:queue:seen:",
        seen_ttl_seconds: int | None = None,
    ) -> None:
        self.client = client
        self.list_key = list_key
        self.seen_prefix = seen_prefix
        self.seen_ttl_seconds = seen_ttl_seconds

    def enqueue(self, message: QueueMessage) -> bool:
        seen_key = f"{self.seen_prefix}{message.idempotency_key}"
        acquired = self.client.set(seen_key, "1", nx=True, ex=self.seen_ttl_seconds)
        if not acquired:
            return False
        try:
            self.client.lpush(self.list_key, message.to_json())
        except Exception:
            self.client.delete(seen_key)
            raise
        return True

    def dequeue(self) -> QueueMessage | None:
        raw = self.client.rpop(self.list_key)
        if raw is None:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return QueueMessage.from_dict(json.loads(raw))

    def is_seen(self, idempotency_key: str) -> bool:
        return bool(self.client.get(f"{self.seen_prefix}{idempotency_key}"))

    def size(self) -> int:
        return int(self.client.llen(self.list_key) or 0)


class Scheduler:
    """Leader-elected scheduler with idempotent enqueue per scheduled slot.

    Production uses Redis; the defaults keep unit tests and the demo runtime
    working with in-memory queue and leader lock.
    """

    def __init__(
        self,
        *,
        spec_provider: Callable[[], Iterable[Any]] | None = None,
        queue: Any | None = None,
        leader_lock: Any | None = None,
        audit: Any | None = None,
        now: Callable[[], datetime] | None = None,
        owner: str = "scheduler",
        leader_ttl_seconds: int = LEADER_LOCK_TTL_SECONDS,
    ) -> None:
        self.spec_provider = spec_provider
        self.queue = queue or InMemoryQueue()
        self.leader_lock = leader_lock or InMemoryLeaderLock(now=now)
        self.audit = audit
        self._now = now or utcnow
        self.owner = owner
        self.leader_ttl_seconds = leader_ttl_seconds

    def _audit(self, event: str, **fields: Any) -> None:
        if self.audit is not None:
            self.audit.emit(str(fields.pop("trace_id", "")), event, **fields)

    @staticmethod
    def idempotency_key(agent_id: str, scheduled_at: datetime) -> str:
        slot = ensure_utc(scheduled_at).strftime("%Y%m%dT%H%M")
        return f"{agent_id}:{slot}"

    def enqueue_spec(
        self,
        spec: Any,
        *,
        run_id: str | None = None,
        trace_id: str | None = None,
        scheduled_at: datetime | None = None,
        idempotency_key: str | None = None,
    ) -> QueueMessage | None:
        when = ensure_utc(scheduled_at or self._now()).replace(second=0, microsecond=0)
        key = idempotency_key or self.idempotency_key(str(spec.id), when)
        message = QueueMessage(
            idempotency_key=key,
            spec_id=str(spec.id),
            spec_version=int(getattr(spec, "version", 1)),
            trace_id=trace_id or str(uuid.uuid4()),
            run_id=run_id,
            scheduled_at=when,
            created_at=ensure_utc(self._now()),
        )
        if not self.queue.enqueue(message):
            self._audit(
                "scheduler.duplicate",
                trace_id=message.trace_id,
                spec_id=message.spec_id,
                idempotency_key=key,
            )
            return None
        self._audit(
            "scheduler.enqueued",
            trace_id=message.trace_id,
            spec_id=message.spec_id,
            spec_version=message.spec_version,
            idempotency_key=key,
            scheduled_at=when.isoformat(),
        )
        return message

    def _is_published(self, spec: Any) -> bool:
        status = getattr(spec, "status", None)
        value = getattr(status, "value", status)
        return str(value).lower() == "published"

    def enqueue_due(self, now: datetime | None = None) -> list[str]:
        if not self.leader_lock.acquire(self.owner, self.leader_ttl_seconds):
            self._audit("scheduler.not_leader")
            return []
        try:
            moment = ensure_utc(now or self._now())
            specs = list(self.spec_provider()) if self.spec_provider is not None else []
            enqueued: list[str] = []
            for spec in specs:
                if not self._is_published(spec):
                    continue
                schedule = getattr(spec, "schedule", "")
                try:
                    cron = parse_cron(schedule)
                except (TypeError, ValueError) as exc:
                    self._audit(
                        "scheduler.invalid_cron",
                        spec_id=str(getattr(spec, "id", "")),
                        schedule=schedule,
                        error=str(exc),
                    )
                    continue
                if not cron.matches(moment):
                    continue
                slot = moment.replace(second=0, microsecond=0)
                key = self.idempotency_key(str(spec.id), slot)
                message = self.enqueue_spec(
                    spec,
                    scheduled_at=slot,
                    idempotency_key=key,
                )
                if message is not None:
                    enqueued.append(message.idempotency_key)
            return enqueued
        finally:
            self.leader_lock.release(self.owner)

    def run_once(self, now: datetime | None = None) -> list[str]:
        return self.enqueue_due(now)
