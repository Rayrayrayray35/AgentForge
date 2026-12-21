from __future__ import annotations

from datetime import datetime, timedelta
from uuid import uuid4

from fastapi import APIRouter, HTTPException

from app.models.schemas import Approval

router = APIRouter(prefix="/approvals", tags=["approvals"])
_approvals: dict[str, Approval] = {}


@router.get("", response_model=list[Approval])
def list_approvals() -> list[Approval]:
    return list(_approvals.values())


@router.post("", response_model=Approval)
def create_approval(payload: dict[str, str]) -> Approval:
    approval = Approval(
        id=str(uuid4()),
        run_id=payload.get("run_id", ""),
        preview=payload.get("preview", ""),
        recipient=payload.get("recipient", "owner"),
        expires_at=datetime.utcnow() + timedelta(hours=24),
    )
    _approvals[approval.id] = approval
    return approval


@router.post("/{approval_id}/approve", response_model=Approval)
def approve(approval_id: str) -> Approval:
    approval = _approvals.get(approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="approval not found")
    approval.status = "approved"
    return approval


@router.post("/{approval_id}/reject", response_model=Approval)
def reject(approval_id: str) -> Approval:
    approval = _approvals.get(approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="approval not found")
    approval.status = "rejected"
    return approval
