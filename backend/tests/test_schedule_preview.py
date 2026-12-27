from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.builder import schedule_for
from app.services.scheduler import parse_cron


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("30 0 * * 1", ["01-04", "01-11", "01-18"]),
        ("0 0 31 * *", ["01-31", "03-31", "05-31"]),
        ("0 1 1 * *", ["01-01", "02-01", "03-01"]),
        ("0 0 29 2 *", ["02-29", "02-29", "02-29"]),
    ],
)
def test_preview_uses_actual_calendar(expression, expected):
    plan = parse_cron(expression)
    now = datetime(2026, 12, 31, 23, 59, tzinfo=UTC)
    result = plan.upcoming(now)
    assert all(t > now and plan.matches(t) for t in result)
    assert [t.strftime("%m-%d") for t in result] == expected
    assert len(set(result)) == 3


def test_preview_strictly_after_current_minute():
    now = datetime(2026, 12, 31, 23, 55, tzinfo=UTC)
    assert [d.minute for d in parse_cron("*/5 * * * *").upcoming(now)] == [0, 5, 10]
    with pytest.raises(ValueError):
        schedule_for("每月31日北京时间07:45汇总新闻")


def test_preview_api_without_side_effects(monkeypatch):
    monkeypatch.setenv("AGENTFORGE_REQUIRE_AUTH", "1")
    with TestClient(app) as c:
        path = "/api/system/schedule-preview"
        assert c.get(path, params={"cron": "0 8 * * *"}).status_code == 401
        result = c.post("/api/auth/login", json={"username": "owner", "password": "owner123"})
        c.headers["X-Auth-Token"] = result.json()["token"]
        before = c.get("/api/runs").json()
        assert c.get(path, params={"cron": "0 8 31 2 *"}).status_code == 422
        assert c.get(path, params={"cron": "0 25 * * *"}).status_code == 422
        assert len(c.get(path, params={"cron": "0 8 * * *"}).json()["times"]) == 3
        assert before == c.get("/api/runs").json()

