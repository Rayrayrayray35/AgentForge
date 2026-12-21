from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException

from app.models.schemas import Run
from app.services.clock import ensure_utc
from app.services.runtime import (
    DuplicateRunError,
    SpecNotFoundError,
    SpecNotPublishedError,
    get_runtime,
)

router = APIRouter(prefix="/runs", tags=["runs"])


def _parse_scheduled_at(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return ensure_utc(value)
    try:
        return ensure_utc(datetime.fromisoformat(str(value)))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="invalid scheduled_at") from exc


@router.post("", response_model=Run)
def create_run(payload: dict[str, Any]) -> Run:
    runtime = get_runtime()
    spec_id = payload.get("spec_id")
    if not spec_id:
        raise HTTPException(status_code=422, detail="spec_id is required")
    spec_version = payload.get("spec_version")
    version: int | None
    if spec_version is None:
        version = None
    else:
        try:
            version = int(spec_version)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="invalid spec_version") from exc
    scheduled_at = _parse_scheduled_at(payload.get("scheduled_at"))
    idempotency_key = payload.get("idempotency_key")
    try:
        return runtime.create_run(
            str(spec_id),
            version,
            scheduled_at=scheduled_at,
            process=True,
            idempotency_key=str(idempotency_key) if idempotency_key is not None else None,
        )
    except SpecNotFoundError as exc:
        raise HTTPException(status_code=404, detail="spec not found") from exc
    except SpecNotPublishedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DuplicateRunError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("", response_model=list[Run])
def list_runs() -> list[Run]:
    runtime = get_runtime()
    runtime.refresh_approvals()
    return runtime.list_runs()


@router.get("/{run_id}", response_model=Run)
def get_run(run_id: str) -> Run:
    runtime = get_runtime()
    runtime.refresh_approvals()
    run = runtime.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return run


@router.get("/{run_id}/trace")
def get_run_trace(run_id: str) -> dict[str, Any]:
    runtime = get_runtime()
    runtime.refresh_approvals()
    if runtime.get_run(run_id) is None:
        raise HTTPException(status_code=404, detail="run not found")
    trace = runtime.get_trace_for_run(run_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="trace not found")
    return trace
