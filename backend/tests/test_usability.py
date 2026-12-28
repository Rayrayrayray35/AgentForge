import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.routes.specs import reset_spec_store
from app.main import app
from app.services import progress
from app.services.model_client import ModelAPIError, ModelClient
from app.services.runtime import get_runtime, reset_runtime
from app.tools.news import NewsCollector


@pytest.fixture
def c(tmp_path, monkeypatch):
    reset_runtime()
    reset_spec_store()
    monkeypatch.setattr(app.state, "db_path", tmp_path / "session.db", raising=False)
    with TestClient(app) as client:
        yield client
    reset_runtime()
    reset_spec_store()


@pytest.mark.parametrize("clock", ["八点半", "8点半", "08:30", "8：30"])
def test_desktop_intent(c, clock):
    prompt = f"工作日早上{clock}汇报三条人工智能领域热门新闻，近三天，英文影响分析"
    result = (
        c.post("/api/specs/draft", json={"prompt": prompt, "timezone": "Asia/Shanghai"})
        .raise_for_status()
        .json()
    )
    assert result["name"] == "人工智能早报"
    assert result["schedule"] == "30 0 * * 1-5"
    assert result["news_mode"] == "offline"
    expected = {
        "language": "en",
        "ranking": "popular",
        "news_days": 3,
        "news_query": "人工智能",
        "news_limit": 3,
        "brief_style": "analysis",
    }
    assert expected.items() <= result.items()
    hints = c.post("/api/specs/interpret", json={"prompt": prompt}).json()
    assert expected.items() <= hints.items()
    assert not c.get("/api/specs").json()


def test_defaults_and_limits(c):
    assert c.post("/api/specs/interpret", json={"prompt": "每天推送五条杭州新闻"}).json() == {
        "news_query": "杭州",
        "news_limit": 5,
    }
    assert c.post(
        "/api/specs/interpret", json={"prompt": "最近24小时 OpenAI 新闻，简短"}
    ).json() == {"news_query": "OpenAI", "brief_style": "short", "news_days": 1}
    assert (
        c.post("/api/specs/draft", json={"prompt": "每天整理二十条人工智能新闻"}).status_code == 422
    )


def test_test_connection_does_not_save_or_leak(c, monkeypatch):
    old = get_runtime().model_config.copy()
    assert not c.post("/api/model/test", json={}).json()["ok"]

    def probe(self, messages, **_):
        assert messages == [{"role": "user", "content": "Reply with OK."}]
        if self.config["api_key"] == "test-only":
            raise ModelAPIError("SECRET-NEVER-ECHO", status_code=401)

    monkeypatch.setattr(ModelClient, "chat", probe)
    bad = c.post("/api/model/test", json={"api_key": "test-only"}).json()
    assert not bad["ok"] and "密钥" in bad["message"] and "SECRET" not in bad["message"]
    assert c.post("/api/model/test", json={"api_key": "fake"}).json()["ok"]
    assert c.post("/api/model/test", json={"base_url": "https://invalid.test"}).status_code == 422
    assert get_runtime().model_config == old


@pytest.mark.parametrize("manual", [False, True])
def test_activity_available_while_queued_and_stops_before_approval(c, monkeypatch, manual):
    def login(user):
        token = c.post("/api/auth/login", json={"username": user, "password": user + "123"}).json()[
            "token"
        ]
        return {"X-Auth-Token": token}

    owner = login("owner")
    other = login("approver")
    assert c.post("/api/model/test", headers=owner, json={}).status_code == 403
    sid = c.post(
        "/api/specs",
        json={
            "name": "News",
            "prompt": "AI 新闻",
            "news_mode": "online",
            "news_query": "人工智能",
            "tools": ["search_web", "read_feed", "send_digest"],
        },
        headers=owner,
    ).json()["id"]
    path = "/api/specs/" + sid
    c.post(path + "/validate", headers=owner).raise_for_status()
    if manual:
        c.post(path + "/publish", headers=owner).raise_for_status()
    started, release = threading.Event(), threading.Event()

    def pause(self, args):
        started.set()
        release.wait(4)
        return {"results": []}

    monkeypatch.setattr(NewsCollector, "search", pause)

    def avoid_network(*_):
        pytest.fail("cancelled before next call")

    monkeypatch.setattr(NewsCollector, "feed", avoid_network)
    task = str(uuid4())
    status = "/api/progress/" + task
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(
            c.post,
            "/api/runs" if manual else path + "/dry-run?version=1",
            json={"spec_id": sid},
            headers=owner | {"X-Activity": task},
        )
        try:
            assert started.wait(3)
            assert c.get(status, headers=other).status_code == 404
            assert "搜索" in c.get(status, headers=owner).json()["steps"][-1]
            assert c.post(status + "/cancel", headers=other).status_code == 404
            assert c.post(status + "/cancel", headers=owner).json()["cancelled"]
        finally:
            release.set()
        assert result.result().json()["state"] == "cancelled"
    assert not progress.active
    assert not get_runtime().orchestrator._snapshots
    assert len(c.get("/api/runs", headers=owner).json()) == int(manual)
    assert not c.get("/api/approvals", headers=owner).json()
