from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.models.schemas import Approval
from app.services.delivery import ApprovalNotFoundError, ApprovalStateError
from app.services.runtime import get_runtime

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("", response_model=list[Approval])
def list_approvals() -> list[Approval]:
    return get_runtime().list_approvals()


@router.post("", response_model=Approval)
def create_approval(payload: dict[str, Any]) -> Approval:
    return get_runtime().create_approval(
        run_id=str(payload.get("run_id", "")),
        preview=str(payload.get("preview", "")),
        recipient=str(payload.get("recipient", "owner")),
    )


@router.post("/{approval_id}/approve", response_model=Approval)
def approve(approval_id: str) -> Approval:
    try:
        approval, _result, _run = get_runtime().approve_and_deliver(approval_id)
        return approval
    except ApprovalNotFoundError as exc:
        raise HTTPException(status_code=404, detail="approval not found") from exc
    except ApprovalStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{approval_id}/reject", response_model=Approval)
def reject(approval_id: str) -> Approval:
    try:
        approval, _run = get_runtime().reject_approval(approval_id)
        return approval
    except ApprovalNotFoundError as exc:
        raise HTTPException(status_code=404, detail="approval not found") from exc
    except ApprovalStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
