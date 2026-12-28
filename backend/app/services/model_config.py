from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

PROVIDERS: dict[str, dict[str, Any]] = {
    "deepseek": {
        "label": "DeepSeek",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "default_model": "deepseek-chat",
        "default_version": "latest",
        "default_base_url": "https://api.deepseek.com",
        "allowed_hosts": ["api.deepseek.com"],
    },
    "qwen": {
        "label": "通义千问 Qwen",
        "models": ["qwen-plus", "qwen-max", "qwen-turbo", "qwen-long"],
        "default_model": "qwen-plus",
        "default_version": "latest",
        "default_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "allowed_hosts": ["dashscope.aliyuncs.com", "dashscope-intl.aliyuncs.com"],
    },
}

# The six tools are runtime adapters, not chat-completion calls. Model APIs are
# language generators; they cannot replace search, fetching, feed parsing,
# document parsing, deterministic diffing or delivery. Keep the matrix explicit
# so the UI can declare unsupported combinations instead of pretending they work.
TOOL_COMPATIBILITY: list[dict[str, Any]] = [
    {
        "tool": "search_web",
        "label": "网页搜索",
        "deepseek": False,
        "qwen": True,
        "reason": "千问可使用百炼原生搜索。DeepSeek 负责拆词，由本机访问搜索引擎。",
    },
    {
        "tool": "fetch_page",
        "label": "页面抓取",
        "deepseek": False,
        "qwen": False,
        "reason": "模型 API 不负责抓取网页；需要 HTTPS 抓取服务并通过 SSRF 校验。",
    },
    {
        "tool": "read_feed",
        "label": "订阅源读取",
        "deepseek": False,
        "qwen": False,
        "reason": "模型 API 不解析 RSS/Atom；需要独立的订阅源读取服务。",
    },
    {
        "tool": "parse_document",
        "label": "文档解析",
        "deepseek": False,
        "qwen": False,
        "reason": "模型 API 不能替代文件解析；只可在本地解析后用于文本摘要，当前未接入。",
    },
    {
        "tool": "diff_snapshot",
        "label": "快照对比",
        "deepseek": False,
        "qwen": False,
        "reason": "设计约束要求确定性 diff，禁止调用模型，保证结果可复现。",
    },
    {
        "tool": "send_digest",
        "label": "简报投递",
        "deepseek": False,
        "qwen": False,
        "reason": "模型 API 不负责投递；需要邮件/Webhook 等投递通道。",
    },
]

MODEL_USES: list[dict[str, Any]] = [
    {
        "use": "builder.draft",
        "label": "Builder 草稿生成",
        "allowed": True,
        "note": "桌面版默认在本地生成草稿。接口显式指定联网后才会向模型提交需求。",
    },
    {
        "use": "digest.synthesis",
        "label": "简报摘要生成",
        "allowed": True,
        "note": "联网模式可根据采集材料生成中文导读和逐条摘要，失败时显示原文摘录。",
    },
]


def default_model_config() -> dict[str, str]:
    info = PROVIDERS["deepseek"]
    return {
        "provider": "deepseek",
        "model": str(info["default_model"]),
        "version": str(info["default_version"]),
        "base_url": str(info["default_base_url"]),
        "api_key": "",
    }


def _public_provider(provider: str, info: dict[str, Any]) -> dict[str, Any]:
    return {
        "label": info["label"],
        "models": list(info["models"]),
        "default_model": info["default_model"],
        "default_version": info["default_version"],
        "default_base_url": info["default_base_url"],
    }


def mask_api_key(api_key: str) -> str:
    if not api_key:
        return ""
    if len(api_key) <= 8:
        return "****"
    return api_key[:3] + "****" + api_key[-3:]


def public_model_config(config: dict[str, str]) -> dict[str, Any]:
    return {
        "provider": config.get("provider", "deepseek"),
        "model": config.get("model", ""),
        "version": config.get("version", ""),
        "base_url": config.get("base_url", ""),
        "api_key_set": bool(config.get("api_key")),
        "api_key_masked": mask_api_key(config.get("api_key", "")),
        "providers": {key: _public_provider(key, info) for key, info in PROVIDERS.items()},
        "compatibility": {
            "tools": TOOL_COMPATIBILITY,
            "model_uses": MODEL_USES,
        },
    }


def update_model_config(
    current: dict[str, str],
    payload: dict[str, Any],
) -> dict[str, str]:
    provider = str(payload.get("provider", current.get("provider", "deepseek"))).strip()
    if provider not in PROVIDERS:
        raise ValueError(f"不支持的模型提供方：{provider}")
    info = PROVIDERS[provider]

    model = str(payload.get("model", current.get("model", info["default_model"]))).strip()
    version = str(payload.get("version", current.get("version", info["default_version"]))).strip()
    base_url = str(payload.get("base_url", info["default_base_url"])).strip().rstrip("/")
    if not model:
        raise ValueError("模型名称不能为空")
    if len(model) > 100:
        raise ValueError("模型名称过长")
    if not version:
        raise ValueError("模型版本不能为空")
    if len(version) > 100:
        raise ValueError("模型版本过长")

    parsed = urlsplit(base_url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("API 地址必须是 HTTPS 地址")
    if parsed.username or parsed.password:
        raise ValueError("API 地址不能包含用户名或密码")
    host = parsed.hostname.lower().rstrip(".")
    allowed_hosts = [str(h).lower() for h in info["allowed_hosts"]]
    if host not in allowed_hosts:
        raise ValueError(f"{info['label']} 的 API 地址应使用：{', '.join(allowed_hosts)}")

    api_key = payload.get("api_key")
    if api_key is None or str(api_key).strip() == "":
        # Preserve a saved key only when the provider did not change.
        if current.get("provider") == provider:
            api_key = current.get("api_key", "")
        else:
            api_key = ""
    else:
        api_key = str(api_key).strip()
    if len(api_key) > 500:
        raise ValueError("API Key 过长")

    return {
        "provider": provider,
        "model": model,
        "version": version,
        "base_url": base_url,
        "api_key": api_key,
    }
