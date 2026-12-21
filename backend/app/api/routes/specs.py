from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, HTTPException

from app.models.schemas import AgentSpec, SpecDraft, SpecStatus, ValidationResult
from app.services.builder import BuilderAgent
from app.services.validator import SpecValidator

router = APIRouter(prefix="/specs", tags=["specs"])
_store: dict[str, AgentSpec] = {}
_builder = BuilderAgent()
_validator = SpecValidator()


@router.post("", response_model=AgentSpec)
def create_spec(draft: SpecDraft) -> AgentSpec:
    spec = AgentSpec(id=str(uuid4()), **draft.model_dump(), created_at=datetime.utcnow())
    _store[spec.id] = spec
    return spec


@router.get("", response_model=list[AgentSpec])
def list_specs() -> list[AgentSpec]:
    return list(_store.values())


@router.get("/{spec_id}", response_model=AgentSpec)
def get_spec(spec_id: str) -> AgentSpec:
    spec = _store.get(spec_id)
    if spec is None:
        raise HTTPException(status_code=404, detail="spec not found")
    return spec


@router.post("/draft", response_model=SpecDraft)
def draft_spec(payload: dict[str, str]) -> SpecDraft:
    prompt = payload.get("prompt", "")
    return _builder.draft(prompt)


@router.post("/{spec_id}/validate", response_model=ValidationResult)
def validate_spec(spec_id: str) -> ValidationResult:
    spec = _store.get(spec_id)
    if spec is None:
        raise HTTPException(status_code=404, detail="spec not found")
    result = _validator.validate(SpecDraft(**spec.model_dump()))
    if result.valid:
        spec.status = SpecStatus.VALIDATED
    return result
