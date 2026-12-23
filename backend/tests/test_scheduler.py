from __future__ import annotations

from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from app.services.audit import AuditLogger
from app.services.scheduler import (
    CronSchedule,
    InMemoryLeaderLock,
    InMemoryQueue,
    QueueMessage,
    RedisLeaderLock,
    RedisQueue,
    Scheduler,
    parse_cron,
)


class FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.lists: dict[str, deque[str]] = defaultdict(deque)

    def set(
        self,
        key: str,
        value: Any,
        *,
        nx: bool = False,
        ex: int | None = None,
    ) -> bool:
        if nx and key in self.store:
            return False
        self.store[key] = value
        return True

    def get(self, key: str) -> Any:
        return self.store.get(key)

    def delete(self, key: str) -> int:
        existed = key in self.store
        self.store.pop(key, None)
        return 1 if existed else 0

    def lpush(self, key: str, value: str) -> int:
        self.lists[key].appendleft(value)
        return len(self.lists[key])

    def rpop(self, key: str) -> str | None:
        if not self.lists[key]:
            return None
        return self.lists[key].pop()

    def llen(self, key: str) -> int:
        return len(self.lists[key])


def test_cron_parsing_and_matching() -> None:
    every_minute = parse_cron("* * * * *")
    assert every_minute.matches(datetime(2026, 1, 5, 12, 34, tzinfo=UTC))

    daily = CronSchedule("0 8 * * *")
    assert daily.matches(datetime(2026, 1, 5, 8, 0, tzinfo=UTC))
    assert not daily.matches(datetime(2026, 1, 5, 8, 1, tzinfo=UTC))

    weekdays = CronSchedule("30 9 * * 1-5")
    monday = datetime(2026, 1, 5, 9, 30, tzinfo=UTC)
    sunday = datetime(2026, 1, 4, 9, 30, tzinfo=UTC)
    assert weekdays.matches(monday)
    assert not weekdays.matches(sunday)

    stepped = CronSchedule("*/15 * * * *")
    assert stepped.matches(datetime(2026, 1, 5, 0, 45, tzinfo=UTC))
    assert not stepped.matches(datetime(2026, 1, 5, 0, 46, tzinfo=UTC))

    dom_only = CronSchedule("0 0 1 * *")
    assert dom_only.matches(datetime(2026, 2, 1, 0, 0, tzinfo=UTC))
    assert not dom_only.matches(datetime(2026, 2, 2, 0, 0, tzinfo=UTC))

    sunday_only = CronSchedule("0 0 * * 7")
    assert sunday_only.matches(sunday.replace(hour=0, minute=0))

    for bad in ("* * * *", "60 * * * *", "*/0 * * * *", "* 24 * * *", "bad"):
        with pytest.raises(ValueError):
            parse_cron(bad)


def test_idempotency_key_is_per_minute_slot() -> None:
    first = Scheduler.idempotency_key(
        "agent-1", datetime(2026, 1, 2, 3, 4, 59, tzinfo=UTC)
    )
    second = Scheduler.idempotency_key(
        "agent-1", datetime(2026, 1, 2, 3, 4, 1, tzinfo=UTC)
    )
    later = Scheduler.idempotency_key(
        "agent-1", datetime(2026, 1, 2, 3, 5, 0, tzinfo=UTC)
    )
    assert first == "agent-1:20260102T0304"
    assert first == second
    assert later == "agent-1:20260102T0305"


def test_in_memory_leader_lock_respects_ttl_and_owner() -> None:
    clock = [datetime(2026, 1, 1, 0, 0, tzinfo=UTC)]
    lock = InMemoryLeaderLock(now=lambda: clock[0])
    assert lock.acquire("scheduler-a", ttl_seconds=30) is True
    assert lock.is_held() is True
    assert lock.acquire("scheduler-b", ttl_seconds=30) is False

    lock.release("scheduler-b")
    assert lock.is_held() is True
    lock.release("scheduler-a")
    assert lock.is_held() is False

    assert lock.acquire("scheduler-a", ttl_seconds=30) is True
    clock[0] += timedelta(seconds=31)
    assert lock.is_held() is False
    assert lock.acquire("scheduler-b", ttl_seconds=30) is True


def test_redis_leader_lock_and_queue_roundtrip() -> None:
    client = FakeRedis()
    lock_a = RedisLeaderLock(client, token="token-a")
    lock_b = RedisLeaderLock(client, token="token-b")
    assert lock_a.acquire() is True
    assert lock_b.acquire() is False
    lock_b.release()
    assert client.get(lock_a.key) == "token-a"
    lock_a.release()
    assert client.get(lock_a.key) is None
    assert lock_b.acquire() is True

    queue = RedisQueue(client)
    message = QueueMessage(
        idempotency_key="spec:20260101T0800",
        spec_id="spec",
        spec_version=2,
        trace_id="trace-1",
        run_id="run-1",
        scheduled_at=datetime(2026, 1, 1, 8, 0, tzinfo=UTC),
        created_at=datetime(2026, 1, 1, 8, 0, 5, tzinfo=UTC),
    )
    assert queue.enqueue(message) is True
    assert queue.enqueue(message) is False
    assert queue.size() == 1
    assert queue.is_seen("spec:20260101T0800") is True
    restored = queue.dequeue()
    assert restored == message
    assert queue.dequeue() is None
    assert RedisQueue(client).enqueue(message) is False


def test_scheduler_enqueues_only_published_matching_specs_idempotently() -> None:
    published = SimpleNamespace(
        id="spec-1", version=2, status="published", schedule="0 8 * * *"
    )
    draft = SimpleNamespace(id="spec-2", version=1, status="draft", schedule="0 8 * * *")
    wrong_time = SimpleNamespace(
        id="spec-3", version=1, status="published", schedule="0 9 * * *"
    )
    bad_cron = SimpleNamespace(
        id="spec-4", version=1, status="published", schedule="not a cron"
    )
    audit = AuditLogger()
    queue = InMemoryQueue()
    scheduler = Scheduler(
        spec_provider=lambda: [published, draft, wrong_time, bad_cron],
        queue=queue,
        audit=audit,
    )
    now = datetime(2026, 1, 1, 8, 0, 45, tzinfo=UTC)
    keys = scheduler.enqueue_due(now)
    assert keys == ["spec-1:20260101T0800"]
    assert queue.size() == 1
    message = queue.dequeue()
    assert message is not None
    assert message.spec_id == "spec-1"
    assert message.spec_version == 2
    assert message.scheduled_at == datetime(2026, 1, 1, 8, 0, tzinfo=UTC)

    assert scheduler.enqueue_due(now.replace(second=59)) == []
    assert queue.size() == 0
    assert scheduler.enqueue_due(now.replace(minute=1)) == []
    assert scheduler.enqueue_due(now + timedelta(days=1)) == ["spec-1:20260102T0800"]
    assert any(item["event"] == "scheduler.duplicate" for item in audit.all_events())
    assert any(item["event"] == "scheduler.invalid_cron" for item in audit.all_events())


def test_scheduler_skips_when_not_leader() -> None:
    published = SimpleNamespace(
        id="spec-1", version=1, status="published", schedule="* * * * *"
    )
    lock = InMemoryLeaderLock()
    assert lock.acquire("other-instance") is True
    audit = AuditLogger()
    scheduler = Scheduler(
        spec_provider=lambda: [published],
        queue=InMemoryQueue(),
        leader_lock=lock,
        audit=audit,
        owner="this-instance",
    )
    assert scheduler.enqueue_due(datetime(2026, 1, 1, 8, 0, tzinfo=UTC)) == []
    assert scheduler.queue.size() == 0
    assert any(item["event"] == "scheduler.not_leader" for item in audit.all_events())


def test_scheduler_explicit_enqueue_dedupes_and_run_once_alias() -> None:
    spec = SimpleNamespace(id="spec-1", version=1, status="published", schedule="* * * * *")
    audit = AuditLogger()
    scheduler = Scheduler(
        spec_provider=lambda: [spec], audit=audit, now=lambda: datetime(2026, 1, 1, tzinfo=UTC)
    )
    first = scheduler.enqueue_spec(spec, idempotency_key="manual-key")
    assert first is not None
    assert scheduler.enqueue_spec(spec, idempotency_key="manual-key") is None
    assert any(item["event"] == "scheduler.duplicate" for item in audit.all_events())
    assert scheduler.run_once(datetime(2026, 1, 1, 0, 0, tzinfo=UTC)) == [
        "spec-1:20260101T0000"
    ]
