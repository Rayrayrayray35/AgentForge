from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, HTTPException

from app.models.schemas import AgentSpec, SpecDraft, SpecStatus, ValidationResult
from app.services.builder import BuilderAgent
from app.services.validator import SpecValidator

router = APIRouter(prefix="/specs", tags=["specs"])
_store: dict[str, AgentSpec] = {}
_versions: dict[str, list[AgentSpec]] = {}
_builder = BuilderAgent()
_validator = SpecValidator()


def _new_spec(draft: SpecDraft, spec_id: str | None = None, version: int = 1) -> AgentSpec:
    return AgentSpec(
        id=spec_id or str(uuid4()),
        **draft.model_dump(),
        version=version,
        status=SpecStatus.DRAFT,
        created_at=datetime.now(UTC),
    )


def reset_spec_store() -> None:
    _store.clear()
    _versions.clear()


def get_spec_version(spec_id: str, version: int | None = None) -> AgentSpec | None:
    if version is None:
        return _store.get(spec_id)
    for candidate in _versions.get(spec_id, []):
        if candidate.version == version:
            return candidate
    spec = _store.get(spec_id)
    if spec is not None and spec.version == version:
        return spec
    return None


def list_published_specs() -> list[AgentSpec]:
    return [spec for spec in _store.values() if spec.status == SpecStatus.PUBLISHED]


@router.post("", response_model=AgentSpec)
def create_spec(draft: SpecDraft) -> AgentSpec:
    spec = _new_spec(draft)
    _store[spec.id] = spec
    _versions[spec.id] = [spec]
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
    return _builder.draft(payload.get("prompt", ""))


@router.post("/{spec_id}/validate", response_model=ValidationResult)
def validate_spec(spec_id: str) -> ValidationResult:
    spec = _store.get(spec_id)
    if spec is None:
        raise HTTPException(status_code=404, detail="spec not found")
    result = _validator.validate(SpecDraft(**spec.model_dump()))
    if result.valid:
        spec.status = SpecStatus.VALIDATED
    return result


@router.post("/{spec_id}/revisions", response_model=AgentSpec)
def revise_spec(spec_id: str, draft: SpecDraft) -> AgentSpec:
    current = _store.get(spec_id)
    if current is None:
        raise HTTPException(status_code=404, detail="spec not found")
    next_version = current.version + 1
    spec = _new_spec(draft, spec_id=spec_id, version=next_version)
    _store[spec_id] = spec
    _versions.setdefault(spec_id, []).append(spec)
    return spec


@router.get("/{spec_id}/versions", response_model=list[AgentSpec])
def list_versions(spec_id: str) -> list[AgentSpec]:
    if spec_id not in _versions:
        raise HTTPException(status_code=404, detail="spec not found")
    return _versions[spec_id]


@router.post("/{spec_id}/publish", response_model=AgentSpec)
def publish_spec(spec_id: str) -> AgentSpec:
    spec = _store.get(spec_id)
    if spec is None:
        raise HTTPException(status_code=404, detail="spec not found")
    if spec.status not in (SpecStatus.VALIDATED, SpecStatus.PUBLISHED):
        raise HTTPException(status_code=409, detail="spec must be validated before publishing")
    spec.status = SpecStatus.PUBLISHED
    return spec


@router.post("/{spec_id}/archive", response_model=AgentSpec)
def archive_spec(spec_id: str) -> AgentSpec:
    spec = _store.get(spec_id)
    if spec is None:
        raise HTTPException(status_code=404, detail="spec not found")
    spec.status = SpecStatus.ARCHIVED
    return spec
