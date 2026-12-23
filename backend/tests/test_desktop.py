import pytest
from fastapi.testclient import TestClient

from app.api.routes.specs import reset_spec_store
from app.main import app, tick
from app.services.runtime import get_runtime, reset_runtime


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(app.state, "db_path", tmp_path / "test.sqlite", raising=False)
    yield
    reset_runtime()
    reset_spec_store()


def prepare(client, **kwargs):
    payload = {
        "name": "news",
        "prompt": "daily news",
        "tools": ["search_web", "send_digest"],
        **kwargs,
    }
    spec = client.post("/api/specs", json=payload).json()
    path = "/api/specs/" + spec["id"]
    assert client.post(path + "/validate").json()["estimated_cost_usd"] == 0.025
    return path, spec["id"]


def test_restart_and_approval_once():
    with TestClient(app) as c:
        path, sid = prepare(c)
        assert c.post(path + "/dry-run?version=1").json()["preview"]
        assert c.get("/api/approvals").json() == []
        assert c.get("/api/runs").json() == []
        assert c.post(path + "/publish").status_code == 200
        run = c.post("/api/runs", json={"spec_id": sid}).json()
        decision = "/api/approvals/" + run["approval_id"] + "/approve"
        assert c.get("/api/workspace").json()["budget"]["reserved"] == 0.005
    with TestClient(app) as c:
        assert c.post(decision).status_code == 200
        assert c.get("/api/workspace").json()["budget"]["reserved"] == 0
    with TestClient(app) as c:
        assert c.post(decision).status_code == 409
        trace = c.get("/api/runs/" + run["id"] + "/trace").json()
        assert trace["state"] == "delivered"
        assert sum(e["amount_usd"] for e in trace["cost_entries"]) == trace["cost_usd"] == 0.025
        assert len([e for e in trace["audit"] if e["event"] == "run.finished"]) == 1
        assert [e["tool"] for e in trace["tool_calls"]] == ["search_web", "send_digest"]


def test_schedule_archive_and_history():
    with TestClient(app) as c:
        path, sid = prepare(c, schedule="* * * * *")
        c.post(path + "/publish")
        assert c.post(path + "/validate").status_code == 200
        assert c.get(path).json()["status"] == "published"
        assert c.post(path + "/archive?version=9").status_code == 409
        c.post("/api/workspace/schedule", json={"enabled": True})
        tick(app.state.store)
        tick(app.state.store)
        runs = c.get("/api/runs").json()
        assert len(runs) == 1
        assert c.post(path + "/archive?version=1").status_code == 200
        assert c.get(path + "/versions").json()[0]["status"] == "published"
        assert c.post("/api/runs", json={"spec_id": sid}).status_code == 409
        assert c.get("/api/runs").json()[0]["state"] == "cancelled"
        assert c.post("/api/approvals/" + runs[0]["approval_id"] + "/approve").status_code == 409


def test_gate_and_monthly_cap():
    with TestClient(app) as c:
        path, sid = prepare(c)
        c.post(path + "/publish")
        assert c.post("/api/approvals", json={}).status_code == 405
        run = c.post("/api/runs", json={"spec_id": sid}).json()
        runtime = get_runtime()
        runtime.approvals._contexts[run["approval_id"]]["digest"] = "changed"
        assert c.post("/api/approvals/" + run["approval_id"] + "/approve").status_code == 409
        runtime.cost_ledger.record("fixture", category="tool", amount_usd=2.975)
        assert c.get("/api/workspace").json()["budget"]["warning"]
        blocked = c.post("/api/runs", json={"spec_id": sid}).json()
        assert blocked["state"] == "budget_stopped"
        assert blocked["tool_calls"] == 0


def test_cron_and_prompt():
    with TestClient(app) as c:
        assert c.post("/api/specs/draft", json={"prompt": "a" * 501}).status_code == 422
        draft = c.post("/api/specs/draft", json={"prompt": "北京时间每周一 07:30 汇总 RSS"}).json()
        assert draft["schedule"] == "30 23 * * 0"
        draft["schedule"] = "0 25 * * *"
        spec = c.post("/api/specs", json=draft).json()
        path = "/api/specs/" + spec["id"]
        assert "schedule" in c.post(path + "/validate").json()["field_errors"]
        assert c.post(path + "/publish").status_code == 409


def test_internal_id_is_not_part_of_outbound_content(monkeypatch):
    from app.api.routes import specs

    identifier = "39411317-80e6-4b0b-b2fd-38f4fe7e4efb"
    monkeypatch.setattr(specs, "uuid4", lambda: identifier)
    with TestClient(app) as c:
        path, sid = prepare(c, autonomy_level=2)
        c.post(path + "/publish")
        run = c.post("/api/runs", json={"spec_id": sid}).json()
        trace = c.get("/api/runs/" + run["id"] + "/trace").json()
        assert trace["spec_id"] == identifier
        assert not trace["policy"]["pii_detected"]
        assert identifier not in trace["digest_preview"]
        assert run["state"] == "awaiting_approval"
