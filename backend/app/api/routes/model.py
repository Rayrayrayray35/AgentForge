from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.services.runtime import get_runtime

router = APIRouter(prefix="/model", tags=["model"])


@router.get("")
def get_model_config() -> dict[str, Any]:
    return get_runtime().get_model_config()


@router.put("")
def update_model_config(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return get_runtime().change_model_config(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
