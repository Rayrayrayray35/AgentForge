import json

import pytest
from fastapi.testclient import TestClient

from app.api.routes.specs import reset_spec_store
from app.main import app
from app.models.schemas import Run, RunState
from app.services.auth import has_permission, permission_for
from app.services.runtime import Runtime, get_runtime, reset_runtime


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(app.state, "db_path", tmp_path / "ops.sqlite", raising=False)
    yield
    reset_runtime()
    reset_spec_store()


def prepare(client: TestClient) -> dict:
    spec = client.post(
        "/api/specs",
        json={
            "name": "ops test",
            "prompt": "daily news digest",
            "tools": ["search_web", "send_digest"],
        },
    ).json()
    assert client.post(f"/api/specs/{spec['id']}/validate").json()["valid"] is True
    assert client.post(f"/api/specs/{spec['id']}/publish").status_code == 200
    return spec


def test_overview_notifications_backup_and_export():
    with TestClient(app) as c:
        spec = prepare(c)
        run = c.post("/api/runs", json={"spec_id": spec["id"]}).json()
        overview = c.get("/api/system/overview").json()
        assert overview["database"]["status"] == "ok"
        assert overview["runs"]["awaiting_approval"] >= 1
        assert any(n["type"] == "approval_pending" for n in overview["notifications"])

        backup = c.post("/api/system/backups").json()
        assert backup["name"].startswith("agentforge-manual-")
        backups = c.get("/api/system/backups").json()
        assert any(item["name"] == backup["name"] for item in backups)

        restored = c.post("/api/system/restore", json={"name": backup["name"]})
        assert restored.status_code == 200
        assert restored.json()["status"] == "restored"
        assert c.get(f"/api/runs/{run['id']}").status_code == 200

        export = c.get("/api/system/export")
        assert export.status_code == 200
        assert "agentforge-export.json" in export.headers["content-disposition"]
        data = json.loads(export.content)
        assert data["runs"]
        assert data["model_config"].get("api_key") in ("", "***")


def test_retry_failed_run_creates_new_run():
    with TestClient(app) as c:
        spec = prepare(c)
        runtime = get_runtime()
        runtime.runs["failed-run"] = Run(
            id="failed-run",
            spec_id=spec["id"],
            spec_version=1,
            state=RunState.FAILED,
            trace_id="failed-trace",
            error="timeout",
        )
        response = c.post("/api/runs/failed-run/retry")
        assert response.status_code == 200
        retried = response.json()
        assert retried["id"] != "failed-run"
        assert retried["state"] == "awaiting_approval"


def test_recover_interrupted_marks_running_failed():
    runtime = Runtime()
    runtime.runs["interrupted"] = Run(
        id="interrupted",
        spec_id="spec-1",
        spec_version=1,
        state=RunState.RUNNING,
        trace_id="trace-interrupted",
    )
    runtime.recover_interrupted()
    run = runtime.get_run("interrupted")
    assert run.state == RunState.FAILED
    assert run.error == "interrupted by restart"
    assert run.finished_at is not None


def test_role_login_and_permission_matrix():
    assert permission_for("POST", "/api/approvals/abc/approve") == "approval:decide"
    assert permission_for("POST", "/api/system/backups") == "system:admin"
    with TestClient(app) as c:
        login = c.post(
            "/api/auth/login", json={"username": "owner", "password": "owner123"}
        )
        assert login.status_code == 200
        token = login.json()["token"]
        user = login.json()["user"]
        assert user["role"] == "owner"
        assert has_permission(user, "run:create") is True
        assert has_permission(user, "approval:decide") is False
        me = c.get("/api/auth/me", headers={"X-Auth-Token": token}).json()
        assert me["user"]["username"] == "owner"
        assert c.post("/api/auth/logout", headers={"X-Auth-Token": token}).status_code == 200


def test_auth_required_rejects_anonymous_and_owner_admin_route(monkeypatch):
    monkeypatch.setenv("AGENTFORGE_REQUIRE_AUTH", "1")
    with TestClient(app) as c:
        assert c.get("/api/specs").status_code == 401
        token = c.post(
            "/api/auth/login", json={"username": "owner", "password": "owner123"}
        ).json()["token"]
        headers = {"X-Auth-Token": token}
        assert c.get("/api/specs", headers=headers).status_code == 200
        assert c.post("/api/system/backups", headers=headers).status_code == 403
