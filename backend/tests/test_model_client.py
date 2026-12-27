from __future__ import annotations

import io
import json
import urllib.error

import pytest
from fastapi.testclient import TestClient

from app.api.routes.specs import reset_spec_store
from app.main import app
from app.services.builder import BuilderAgent
from app.services.model_client import (
    ModelAPIError,
    ModelClient,
    ModelDraftProvider,
    ModelResponse,
)
from app.services.runtime import Runtime, reset_runtime, set_runtime


class FakeHTTPResponse:
    status = 200

    def __init__(self, payload: dict):
        self._payload = payload

    def read(self, size=-1) -> bytes:
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def model_config(**overrides):
    config = {
        "provider": "deepseek",
        "model": "deepseek-chat",
        "version": "latest",
        "base_url": "https://api.deepseek.com",
        "api_key": "***",
    }
    config.update(overrides)
    return config


def test_model_client_sends_openai_compatible_request():
    captured = {}

    def opener(request, timeout=None):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["headers"] = dict(request.header_items())
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeHTTPResponse(
            {
                "model": "deepseek-chat",
                "choices": [{"message": {"content": '{"name": "demo"}'}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            }
        )

    client = ModelClient(model_config(), timeout=12, opener=opener)
    response = client.chat([{"role": "user", "content": "hello"}])

    assert response.content == '{"name": "demo"}'
    assert response.usage["prompt_tokens"] == 10
    assert captured["url"] == "https://api.deepseek.com/chat/completions"
    assert captured["timeout"] == 12
    assert captured["payload"]["model"] == "deepseek-chat"
    assert captured["payload"]["stream"] is False
    assert captured["headers"]["Authorization"] == "Bearer ***"


def test_model_client_requires_api_key_and_reports_http_error():
    with pytest.raises(ModelAPIError, match="API Key"):
        ModelClient(model_config(api_key="")).chat([{"role": "user", "content": "hi"}])

    def failing_opener(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url,
            401,
            "Unauthorized",
            {},
            io.BytesIO(b'{"error": "invalid key"}'),
        )

    with pytest.raises(ModelAPIError) as exc_info:
        ModelClient(model_config(), opener=failing_opener).chat(
            [{"role": "user", "content": "hi"}]
        )
    assert exc_info.value.status_code == 401
    assert "HTTP 401" in str(exc_info.value)


def test_model_draft_provider_parses_json_and_validates_spec():
    class FakeClient:
        def chat(self, messages, **kwargs):
            assert "ONLY one JSON object" in messages[0]["content"]
            return ModelResponse(
                content=json.dumps(
                    {
                        "name": "AI Daily",
                        "prompt": "daily AI news",
                        "schedule": "0 8 * * *",
                        "tools": ["search_web", "send_digest"],
                        "autonomy_level": 1,
                        "owner_id": "owner",
                    }
                ),
                model="deepseek-chat",
                usage={},
                raw={},
            )

    builder = BuilderAgent(provider=ModelDraftProvider(FakeClient()))
    draft = builder.draft("每天早上汇总 AI 新闻")
    assert draft.name == "AI Daily"
    assert draft.tools[0].value == "search_web"


def test_draft_route_uses_saved_model_config(monkeypatch):
    reset_runtime()
    reset_spec_store()
    runtime = Runtime()
    runtime.model_config.update(model_config())
    set_runtime(runtime)

    def fake_chat(self, messages, **kwargs):
        return ModelResponse(
            content=json.dumps(
                {
                    "name": "Model Briefing",
                    "prompt": "daily AI news",
                    "schedule": "0 8 * * *",
                    "tools": ["search_web", "send_digest"],
                    "autonomy_level": 1,
                    "owner_id": "owner",
                }
            ),
            model="deepseek-chat",
            usage={},
            raw={},
        )

    monkeypatch.setattr(ModelClient, "chat", fake_chat)
    try:
        with TestClient(app) as client:
            response = client.post("/api/specs/draft", json={"prompt": "每天早上汇总 AI 新闻", "news_mode": "online"})
            assert response.status_code == 200
            assert response.json()["name"] == "Model Briefing"
    finally:
        reset_runtime()
        reset_spec_store()
