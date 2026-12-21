from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, HTTPException

from app.models.schemas import Run, RunState

router = APIRouter(prefix="/runs", tags=["runs"])
_runs: dict[str, Run] = {}


@router.post("", response_model=Run)
def create_run(payload: dict[str, str]) -> Run:
    run = Run(
        id=str(uuid4()),
        spec_id=payload.get("spec_id", "demo-spec"),
        spec_version=int(payload.get("spec_version", 1)),
        state=RunState.QUEUED,
        scheduled_at=datetime.utcnow(),
        trace_id=str(uuid4()),
    )
    _runs[run.id] = run
    return run


@router.get("", response_model=list[Run])
def list_runs() -> list[Run]:
    return list(_runs.values())


@router.get("/{run_id}", response_model=Run)
def get_run(run_id: str) -> Run:
    run = _runs.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return run
