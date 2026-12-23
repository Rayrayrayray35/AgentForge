from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.models.schemas import Approval
from app.services.delivery import ApprovalNotFoundError, ApprovalStateError
from app.services.runtime import get_runtime

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("", response_model=list[Approval])
def list_approvals() -> list[Approval]:
    return get_runtime().list_approvals()


# Only the orchestrator may create an approval with a pinned version.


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
