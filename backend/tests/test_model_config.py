import json

import pytest
from fastapi.testclient import TestClient

from app.api.routes.specs import reset_spec_store
from app.main import app
from app.services.runtime import reset_runtime

TOOLS = [
    "search_web",
    "fetch_page",
    "read_feed",
    "parse_document",
    "diff_snapshot",
    "send_digest",
]


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(app.state, "db_path", tmp_path / "model.sqlite", raising=False)
    yield
    reset_runtime()
    reset_spec_store()


def test_default_model_configuration_and_compatibility():
    with TestClient(app) as c:
        data = c.get("/api/model").json()
        assert data["provider"] == "deepseek"
        assert data["api_key_set"] is False
        assert data["api_key_masked"] == ""
        assert [item["tool"] for item in data["compatibility"]["tools"]] == TOOLS
        for item in data["compatibility"]["tools"]:
            assert item["deepseek"] is False
            assert item["qwen"] == (item["tool"] == "search_web")
            assert item["reason"]


def test_update_qwen_config_masks_key_and_persists():
    payload = {
        "provider": "qwen",
        "model": "qwen-plus",
        "version": "2025-latest",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "api_key": "sk-test-secret-value",
    }
    with TestClient(app) as c:
        updated = c.put("/api/model", json=payload).json()
        assert updated["provider"] == "qwen"
        assert updated["model"] == "qwen-plus"
        assert updated["version"] == "2025-latest"
        assert updated["api_key_set"] is True
        assert updated["api_key_masked"] == "sk-****lue"
        assert "sk-test-secret-value" not in json.dumps(updated)

    with TestClient(app) as c:
        restored = c.get("/api/model").json()
        assert restored["provider"] == "qwen"
        assert restored["model"] == "qwen-plus"
        assert restored["api_key_set"] is True


def test_blank_key_preserves_same_provider_and_clears_on_switch():
    with TestClient(app) as c:
        c.put("/api/model", json={"provider": "qwen", "api_key": "sk-qwen-key"})
        same = c.put("/api/model", json={"provider": "qwen", "api_key": ""}).json()
        assert same["api_key_set"] is True

        switched = c.put("/api/model", json={"provider": "deepseek", "api_key": ""}).json()
        assert switched["provider"] == "deepseek"
        assert switched["api_key_set"] is False


def test_model_config_rejects_untrusted_base_url():
    with TestClient(app) as c:
        response = c.put(
            "/api/model",
            json={
                "provider": "deepseek",
                "model": "deepseek-chat",
                "version": "latest",
                "base_url": "https://evil.example.com/v1",
            },
        )
        assert response.status_code == 422
        assert "API 地址" in response.json()["detail"]
