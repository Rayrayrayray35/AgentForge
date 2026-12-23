from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api.routes.specs import reset_spec_store
from app.main import app
from app.services.runtime import Runtime, reset_runtime, set_runtime
from app.services.scheduler import QueueMessage

client = TestClient(app)


def public_resolver(host: str) -> list[str]:
    return ["93.184.216.34"]


@pytest.fixture
def runtime() -> Iterator[Runtime]:
    reset_runtime()
    reset_spec_store()
    rt = Runtime(resolver=public_resolver)
    set_runtime(rt)
    yield rt
    reset_runtime()
    reset_spec_store()


def spec_payload(
    *,
    tools: list[str] | None = None,
    autonomy_level: int = 1,
    schedule: str = "0 8 * * *",
    name: str = "AI Briefing",
) -> dict[str, object]:
    return {
        "name": name,
        "prompt": "Summarize AI news from approved sources",
        "schedule": schedule,
        "tools": tools or ["search_web", "send_digest"],
        "autonomy_level": autonomy_level,
        "owner_id": "owner",
    }


def publish_spec(**kwargs: object) -> dict[str, object]:
    created = client.post("/api/specs", json=spec_payload(**kwargs))
    assert created.status_code == 200
    spec_id = created.json()["id"]
    validation = client.post(f"/api/specs/{spec_id}/validate")
    assert validation.status_code == 200
    assert validation.json()["valid"] is True
    published = client.post(f"/api/specs/{spec_id}/publish")
    assert published.status_code == 200
    return published.json()


def test_published_spec_run_awaits_approval_then_approves_and_delivers_once(
    runtime: Runtime,
) -> None:
    spec = publish_spec()
    response = client.post("/api/runs", json={"spec_id": spec["id"]})
    assert response.status_code == 200
    run = response.json()
    assert run["state"] == "awaiting_approval"
    assert run["spec_version"] == 1
    assert run["steps"] == 2
    assert run["tool_calls"] == 1
    assert run["cost_usd"] == pytest.approx(0.02)
    assert run["approval_id"]

    trace_response = client.get(f"/api/runs/{run['id']}/trace")
    assert trace_response.status_code == 200
    trace = trace_response.json()
    assert trace["trace_id"] == run["trace_id"]
    assert trace["spec_version"] == 1
    assert trace["state"] == "awaiting_approval"
    assert trace["tool_call_count"] == 1
    assert [call["tool"] for call in trace["tool_calls"]] == ["search_web"]
    assert trace["cost_usd"] == pytest.approx(0.02)
    assert trace["approval"]["id"] == run["approval_id"]
    assert trace["policy"]["requires_approval"] is True
    assert "send_digest" not in [call["tool"] for call in trace["tool_calls"]]

    approvals = client.get("/api/approvals").json()
    pending = [item for item in approvals if item["id"] == run["approval_id"]]
    assert len(pending) == 1
    assert pending[0]["status"] == "pending"

    approved_response = client.post(f"/api/approvals/{run['approval_id']}/approve")
    assert approved_response.status_code == 200
    approved = approved_response.json()
    assert approved["status"] == "approved"
    assert approved["used_at"] is not None

    delivered = client.get(f"/api/runs/{run['id']}").json()
    assert delivered["state"] == "delivered"
    assert delivered["error"] is None
    assert delivered["tool_calls"] == 2
    assert delivered["cost_usd"] == pytest.approx(0.025)
    assert delivered["finished_at"] is not None

    delivered_trace = client.get(f"/api/runs/{run['id']}/trace").json()
    assert delivered_trace["state"] == "delivered"
    assert delivered_trace["tool_call_count"] == 2
    assert [call["tool"] for call in delivered_trace["tool_calls"]] == [
        "search_web",
        "send_digest",
    ]
    assert delivered_trace["delivery"]["status"] == "sent"
    assert delivered_trace["approval"]["used_at"] is not None
    assert delivered_trace["cost_usd"] == pytest.approx(0.025)

    calls = runtime.gateway.calls_for(run["trace_id"])
    assert [call["tool"] for call in calls].count("send_digest") == 1
    assert runtime.cost_ledger.total_for(run["trace_id"]) == pytest.approx(0.025)

    second = client.post(f"/api/approvals/{run['approval_id']}/approve")
    assert second.status_code == 409
    calls_after = runtime.gateway.calls_for(run["trace_id"])
    assert [call["tool"] for call in calls_after].count("send_digest") == 1


def test_rejecting_approval_marks_run_rejected_without_send(runtime: Runtime) -> None:
    spec = publish_spec()
    run = client.post("/api/runs", json={"spec_id": spec["id"]}).json()
    response = client.post(f"/api/approvals/{run['approval_id']}/reject")
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"

    rejected_run = client.get(f"/api/runs/{run['id']}").json()
    assert rejected_run["state"] == "rejected"
    assert rejected_run["error"] == "approval rejected"
    trace = client.get(f"/api/runs/{run['id']}/trace").json()
    assert trace["state"] == "rejected"
    assert "send_digest" not in [call["tool"] for call in trace["tool_calls"]]
    assert [call["tool"] for call in runtime.gateway.calls_for(run["trace_id"])] == [
        "search_web"
    ]

    second = client.post(f"/api/approvals/{run['approval_id']}/reject")
    assert second.status_code == 409


def test_unpublished_missing_and_pinned_spec_versions(runtime: Runtime) -> None:
    draft_payload = spec_payload()
    draft = client.post("/api/specs", json=draft_payload).json()
    unpublished = client.post("/api/runs", json={"spec_id": draft["id"]})
    assert unpublished.status_code == 409

    missing = client.post("/api/runs", json={"spec_id": "missing-spec"})
    assert missing.status_code == 404

    invalid = client.post("/api/runs", json={})
    assert invalid.status_code == 422

    published = publish_spec()
    revised = client.post(
        f"/api/specs/{published['id']}/revisions",
        json={**draft_payload, "name": "Revised briefing"},
    )
    assert revised.status_code == 200
    assert revised.json()["version"] == 2
    assert revised.json()["status"] == "draft"

    run_v2 = client.post(
        "/api/runs", json={"spec_id": published["id"], "spec_version": 2}
    )
    assert run_v2.status_code == 409
    run_missing_version = client.post(
        "/api/runs", json={"spec_id": published["id"], "spec_version": 99}
    )
    assert run_missing_version.status_code == 404

    run_v1 = client.post(
        "/api/runs", json={"spec_id": published["id"], "spec_version": 1}
    )
    assert run_v1.status_code == 200
    assert run_v1.json()["spec_version"] == 1
    assert run_v1.json()["state"] == "awaiting_approval"


def test_manual_idempotency_key_prevents_duplicate_runs(runtime: Runtime) -> None:
    spec = publish_spec()
    payload = {"spec_id": spec["id"], "idempotency_key": "manual-slot-1"}
    first = client.post("/api/runs", json=payload)
    assert first.status_code == 200
    second = client.post("/api/runs", json=payload)
    assert second.status_code == 409
    assert len(runtime.list_runs()) == 1


def test_runtime_tick_enqueues_per_slot_idempotently(runtime: Runtime) -> None:
    spec = publish_spec(schedule="0 8 * * *")
    moment = datetime(2026, 1, 1, 8, 0, tzinfo=UTC)
    first = runtime.tick(moment)
    assert len(first) == 1
    assert first[0].spec_id == spec["id"]
    assert first[0].state.value == "awaiting_approval"
    assert first[0].scheduled_at == moment

    assert runtime.tick(moment.replace(second=30)) == []
    assert runtime.tick(moment.replace(minute=1)) == []

    next_day = runtime.tick(moment + timedelta(days=1))
    assert len(next_day) == 1
    assert next_day[0].id != first[0].id


def test_scheduled_at_is_truncated_and_invalid_rejected(runtime: Runtime) -> None:
    spec = publish_spec()
    response = client.post(
        "/api/runs",
        json={"spec_id": spec["id"], "scheduled_at": "2026-01-01T08:00:45+00:00"},
    )
    assert response.status_code == 200
    run = response.json()
    assert run["scheduled_at"].startswith("2026-01-01T08:00:00")
    trace = client.get(f"/api/runs/{run['id']}/trace").json()
    assert trace["scheduled_at"].startswith("2026-01-01T08:00:00")

    bad = client.post(
        "/api/runs", json={"spec_id": spec["id"], "scheduled_at": "not-a-date"}
    )
    assert bad.status_code == 422


def test_l2_owner_only_spec_auto_delivers_through_api(runtime: Runtime) -> None:
    spec = publish_spec(autonomy_level=2)
    for _ in range(3):
        gated = client.post("/api/runs", json={"spec_id": spec["id"]}).json()
        assert gated["state"] == "awaiting_approval"
        assert client.post(f"/api/approvals/{gated['approval_id']}/approve").status_code == 200
    response = client.post("/api/runs", json={"spec_id": spec["id"]})
    assert response.status_code == 200
    run = response.json()
    assert run["state"] == "delivered"
    assert run["tool_calls"] == 2
    assert run["cost_usd"] == pytest.approx(0.025)
    assert run["approval_id"]

    trace = client.get(f"/api/runs/{run['id']}/trace").json()
    assert trace["state"] == "delivered"
    assert trace["tool_call_count"] == 2
    assert trace["approval"]["status"] == "approved"
    assert trace["delivery"]["status"] == "sent"
    calls = runtime.gateway.calls_for(run["trace_id"])
    assert [call["tool"] for call in calls].count("send_digest") == 1


def test_internal_spec_id_is_not_treated_as_pii(
    runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api.routes import specs

    identifier = "39411317-80e6-4b0b-b2fd-38f4fe7e4efb"
    monkeypatch.setattr(specs, "uuid4", lambda: identifier)
    spec = publish_spec()
    run = client.post("/api/runs", json={"spec_id": spec["id"]}).json()
    trace = client.get(f"/api/runs/{run['id']}/trace").json()
    assert trace["policy"]["pii_detected"] is False
    assert identifier not in trace["digest_preview"]


def test_expired_approval_marks_run_expired_and_blocks_approve() -> None:
    reset_runtime()
    reset_spec_store()
    clock = [datetime(2026, 1, 1, 8, 0, tzinfo=UTC)]
    rt = Runtime(resolver=public_resolver, now=lambda: clock[0])
    set_runtime(rt)
    try:
        spec = publish_spec()
        run = client.post("/api/runs", json={"spec_id": spec["id"]}).json()
        assert run["state"] == "awaiting_approval"
        approval = client.get("/api/approvals").json()[0]
        assert approval["expires_at"].startswith("2026-01-02T08:00:00")

        clock[0] += timedelta(hours=24, seconds=1)
        approvals = client.get("/api/approvals").json()
        assert approvals[0]["status"] == "expired"
        expired_run = client.get(f"/api/runs/{run['id']}").json()
        assert expired_run["state"] == "expired"
        assert expired_run["error"] == "approval expired"
        trace = client.get(f"/api/runs/{run['id']}/trace").json()
        assert trace["state"] == "expired"
        assert trace["approval"]["status"] == "expired"

        approve = client.post(f"/api/approvals/{approval['id']}/approve")
        assert approve.status_code == 409
        assert [call["tool"] for call in rt.gateway.calls_for(run["trace_id"])] == [
            "search_web"
        ]
    finally:
        reset_runtime()
        reset_spec_store()


def test_missing_run_and_approval_return_404(runtime: Runtime) -> None:
    assert client.get("/api/runs/missing").status_code == 404
    assert client.get("/api/runs/missing/trace").status_code == 404
    assert client.post("/api/approvals/missing/approve").status_code == 404
    assert client.post("/api/approvals/missing/reject").status_code == 404


def test_worker_records_failed_run_when_spec_cannot_be_resolved() -> None:
    reset_runtime()
    reset_spec_store()
    rt = Runtime(
        resolver=public_resolver,
        spec_resolver=lambda spec_id, version: None,
    )
    set_runtime(rt)
    try:
        message = QueueMessage(
            idempotency_key="queued-missing:20260101T0800",
            spec_id="missing",
            spec_version=1,
            trace_id="trace-missing",
            run_id="run-missing",
            scheduled_at=datetime(2026, 1, 1, 8, 0, tzinfo=UTC),
        )
        assert rt.queue.enqueue(message) is True
        processed = rt.worker.drain()
        assert len(processed) == 1
        assert processed[0].id == "run-missing"
        assert processed[0].state.value == "failed"
        assert "spec not found" in (processed[0].error or "")
        trace = rt.trace_store.get("trace-missing")
        assert trace is not None
        assert trace["state"] == "failed"
        assert trace["tool_call_count"] == 0
    finally:
        reset_runtime()
        reset_spec_store()
