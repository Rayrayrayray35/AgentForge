from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable


class ModelAPIError(ValueError):
    """A model provider call failed; callers may fall back to deterministic mode."""

    def __init__(self, message: str, *, category: str = "model_error", status_code: int | None = None) -> None:
        super().__init__(message)
        self.category = category
        self.status_code = status_code


@dataclass
class ModelResponse:
    content: str
    model: str
    usage: dict[str, Any]
    raw: dict[str, Any]


class ModelClient:
    """OpenAI-compatible chat-completions client for DeepSeek and Qwen.

    The configured base_url is validated when the settings are saved. The client
    sends a single non-streaming request and never logs the API key.
    """

    def __init__(
        self,
        config: dict[str, str],
        *,
        timeout: float = 45.0,
        opener: Callable[..., Any] | None = None,
    ) -> None:
        self.config = config
        self.timeout = timeout
        self._opener = opener or urllib.request.urlopen

    @property
    def endpoint(self) -> str:
        base_url = str(self.config.get("base_url", "")).rstrip("/")
        return f"{base_url}/chat/completions"

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> ModelResponse:
        api_key = str(self.config.get("api_key", "")).strip()
        model = str(self.config.get("model", "")).strip()
        if not api_key:
            raise ModelAPIError("未配置 API Key", category="config")
        if not model:
            raise ModelAPIError("未配置模型名称", category="config")
        if not str(self.config.get("base_url", "")).strip():
            raise ModelAPIError("未配置 API 地址", category="config")

        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "stream": False,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "AgentForge/0.2",
            },
            method="POST",
        )
        try:
            with self._opener(request, timeout=self.timeout) as response:
                raw_bytes = response.read()
                status = getattr(response, "status", 200)
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", errors="replace")[:500]
            except Exception:  # noqa: BLE001 - error body is best-effort
                pass
            raise ModelAPIError(
                f"模型 API 返回 HTTP {exc.code}: {body or exc.reason}",
                category="http",
                status_code=exc.code,
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModelAPIError(f"模型 API 连接失败：{exc}", category="network") from exc

        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ModelAPIError("模型 API 返回的不是合法 JSON", category="parse") from exc
        if not isinstance(data, dict):
            raise ModelAPIError("模型 API 返回格式异常", category="parse")
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelAPIError("模型 API 返回缺少 choices[0].message.content", category="parse") from exc
        if not isinstance(content, str) or not content.strip():
            raise ModelAPIError("模型返回空内容", category="empty")
        return ModelResponse(
            content=content.strip(),
            model=str(data.get("model") or model),
            usage=data.get("usage") if isinstance(data.get("usage"), dict) else {},
            raw=data,
        )


class ModelDraftProvider:
    """Provider adapter that turns a user prompt into a validated SpecDraft."""

    def __init__(self, client: ModelClient) -> None:
        self.client = client

    def draft(self, prompt: str) -> dict[str, Any]:
        system = (
            "You are the Builder Agent for AgentForge, a recurring information-briefing studio. "
            "Return ONLY one JSON object, no markdown fences, with these keys: "
            "name, prompt, schedule, tools, autonomy_level, owner_id. "
            "schedule must be a 5-field UTC cron expression. "
            "tools must be a subset of: search_web, fetch_page, read_feed, parse_document, "
            "diff_snapshot, send_digest. autonomy_level must be 0, 1 or 2. "
            "Do not invent tools outside that list. Keep prompt close to the user's request."
        )
        response = self.client.chat(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=800,
        )
        text = response.content.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.lower().startswith("json"):
                text = text[4:]
            text = text.strip()
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ModelAPIError("模型返回的草稿不是合法 JSON", category="parse") from exc
        if isinstance(payload, dict) and isinstance(payload.get("spec"), dict):
            payload = payload["spec"]
        if not isinstance(payload, dict):
            raise ModelAPIError("模型返回的草稿顶层必须是 JSON 对象", category="parse")
        return payload
