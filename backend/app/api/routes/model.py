from __future__ import annotations

from http.client import HTTPException as ConnectionErrorHTTP
from typing import Any

from fastapi import APIRouter, HTTPException

from app.services.model_client import ModelAPIError, ModelClient
from app.services.model_config import update_model_config
from app.services.runtime import get_runtime

router = APIRouter(prefix="/model", tags=["model"])


@router.get("")
def get_model_config() -> dict[str, Any]:
    return get_runtime().get_model_config()


@router.put("")
def save_model_config(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return get_runtime().change_model_config(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/test")
def test_connection(payload: dict[str, Any]) -> dict:
    """Explicit admin action. Never save test values or send user content."""
    try:
        config = update_model_config(get_runtime().model_config, payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not config["api_key"]:
        return {"ok": False, "message": "请先填写 API Key，再测试连接。"}
    try:
        ModelClient(config, timeout=12).chat(
            [{"role": "user", "content": "Reply with OK."}], max_tokens=32
        )
    except ModelAPIError as exc:
        errors = {
            401: "密钥无效，请重新填写 API Key。",
            402: "模型账户余额不足，请检查账户。",
            403: "没有访问权限，请检查密钥或模型授权。",
            404: "请核对模型名称与 API 地址。",
            429: "调用受限，请检查额度或稍后重试。",
            400: "模型参数不匹配，请检查模型名称。",
        }
        return {
            "ok": False,
            "message": errors.get(exc.status_code, "模型未能正常响应，请检查网络和模型配置。"),
        }
    except (OSError, ValueError, ConnectionErrorHTTP):
        return {"ok": False, "message": "无法连接模型，请核对网络和模型地址。"}
    return {"ok": True, "message": "连接成功，模型已响应。测试没有保存配置。"}
