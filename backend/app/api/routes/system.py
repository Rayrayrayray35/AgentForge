from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.api.routes import specs as specs_routes
from app.services.runtime import get_runtime
from app.services.scheduler import parse_cron
from app.services.system_status import build_overview

router = APIRouter(prefix="/system", tags=["system"])


def _store(request: Request):
    return getattr(request.app.state, "store", None)


@router.get("/overview")
def overview(request: Request) -> dict[str, Any]:
    return build_overview(get_runtime(), _store(request))


@router.get("/backups")
def list_backups(request: Request) -> list[dict[str, Any]]:
    store = _store(request)
    return store.list_backups() if store is not None else []


@router.post("/backups")
def create_backup(request: Request) -> dict[str, Any]:
    store = _store(request)
    if store is None:
        raise HTTPException(status_code=409, detail="当前运行没有启用本地持久化")
    return store.backup("manual")


@router.post("/restore")
def restore_backup(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    store = _store(request)
    if store is None:
        raise HTTPException(status_code=409, detail="当前运行没有启用本地持久化")
    name = str(payload.get("name", "")).strip()
    if not name:
        raise HTTPException(status_code=422, detail="缺少备份文件名")
    try:
        store.restore_backup(name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "status": "restored",
        "name": name,
        "restored_at": datetime.now(UTC).isoformat(),
        "overview": build_overview(get_runtime(), store),
    }


@router.get("/export")
def export_data(request: Request) -> JSONResponse:
    rt = get_runtime()
    store = _store(request)
    payload = {
        "exported_at": datetime.now(UTC).isoformat(),
        "specs": specs_routes._store,
        "versions": specs_routes._versions,
        "runs": rt.runs,
        "approvals": rt.approvals._approvals,
        "traces": rt.trace_store._traces,
        "audit": rt.audit._events,
        "cost_entries": rt.cost_ledger._entries,
        "model_config": {
            **rt.model_config,
            "api_key": "***" if rt.model_config.get("api_key") else "",
        },
        "persistent": store is not None,
    }
    return JSONResponse(
        content=jsonable_encoder(payload),
        headers={
            "Content-Disposition": "attachment; filename=agentforge-export.json"
        },
    )

@router.get("/schedule-preview")
def schedule_preview(cron: str) -> dict[str, list[datetime]]:
    if len(cron) > 120:
        raise HTTPException(422, "计划表达式过长")
    try:
        times = parse_cron(cron).upcoming(datetime.now(UTC))
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, "请检查计划中的时间、日期和星期范围") from exc
    if not times:
        raise HTTPException(422, "计划没有有效的执行日期，请调整月份或日期")
    return {"times": times}
