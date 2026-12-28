from __future__ import annotations

import re
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, HTTPException

from app.models.schemas import AgentSpec, SpecDraft, SpecStatus, ValidationResult
from app.services.builder import BuilderAgent, schedule_for
from app.services.intent import clock_text, infer
from app.services.model_client import ModelClient, ModelDraftProvider
from app.services.runtime import Runtime, get_runtime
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
    if spec_id in _store and _store[spec_id].status == SpecStatus.ARCHIVED:
        return None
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
    text = payload.get("prompt", "").strip()
    if not text or len(text) > 500:
        raise HTTPException(422, "prompt 请输入 1 到 500 个字符")
    try:
        config = get_runtime().model_config
        if payload.get("news_mode") == "online" and config.get("api_key"):
            builder = BuilderAgent(provider=ModelDraftProvider(ModelClient(config)))
        else:
            builder = _builder
        return builder.draft(text, beijing=payload.get("timezone") == "Asia/Shanghai")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def checked(spec_id: str, version: int | None) -> AgentSpec:
    spec = get_spec(spec_id)
    if version is not None and spec.version != version:
        raise HTTPException(409, "版本已更新，请刷新")
    return spec


def transition(spec: AgentSpec, status: SpecStatus) -> AgentSpec:
    updated = spec.model_copy(update={"status": status}, deep=True)
    _store[spec.id] = updated
    if status != SpecStatus.ARCHIVED:
        _versions[spec.id][-1] = updated
    get_runtime().audit.emit(f"spec:{spec.id}", f"spec.{status.value}", version=spec.version)
    return updated


@router.post("/{spec_id}/validate", response_model=ValidationResult)
def validate_spec(spec_id: str, version: int | None = None) -> ValidationResult:
    spec = checked(spec_id, version)
    if spec.status == SpecStatus.ARCHIVED:
        raise HTTPException(409, "已归档，请先创建新版本")
    result = _validator.validate(SpecDraft(**spec.model_dump()))
    if result.valid and spec.status == SpecStatus.DRAFT:
        transition(spec, SpecStatus.VALIDATED)
    return result


@router.post("/{spec_id}/revisions", response_model=AgentSpec)
def revise_spec(spec_id: str, draft: SpecDraft, version: int | None = None) -> AgentSpec:
    current = checked(spec_id, version)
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
def publish_spec(spec_id: str, version: int | None = None) -> AgentSpec:
    spec = checked(spec_id, version)
    if spec.status not in (SpecStatus.VALIDATED, SpecStatus.PUBLISHED):
        raise HTTPException(status_code=409, detail="spec must be validated before publishing")
    return transition(spec, SpecStatus.PUBLISHED)


@router.post("/{spec_id}/archive", response_model=AgentSpec)
def archive_spec(spec_id: str, version: int | None = None) -> AgentSpec:
    spec = checked(spec_id, version)
    get_runtime().cancel_pending(spec_id)
    return transition(spec, SpecStatus.ARCHIVED)


@router.post("/{spec_id}/dry-run")
def dry_run(spec_id: str, version: int) -> dict:
    spec = checked(spec_id, version)
    if spec.status not in (SpecStatus.VALIDATED, SpecStatus.PUBLISHED):
        raise HTTPException(409, "请先校验版本")
    # Isolated stores and explicit L1 ensure no delivery or production state change.
    preview = spec.model_copy(update={"autonomy_level": 1}, deep=True)
    current = get_runtime()
    isolated = Runtime(allowed_domains=current.allowed_domains, blocked_domains=current.blocked_domains)
    isolated.orchestrator.search_db = getattr(current.orchestrator, "search_db", None)
    isolated.orchestrator.model_config = dict(current.model_config)
    result = isolated.orchestrator.run(preview, version)
    return {
        "preview": result["digest_preview"],
        "error": result["error"],
        "cost_usd": result["cost_usd"],
        "state": result["state"],
    }


@router.post("/interpret")
def interpret(payload: dict[str, str]) -> dict:
    text = payload.get("prompt", "").strip()
    if not text or len(text) > 500:
        raise HTTPException(422, "请输入 1 至 500 个字符")
    try:
        hints = infer(text)
        if re.search(r"\d\s*(?:点|[:：]\d|am|pm)", clock_text(text), re.IGNORECASE):
            hints["schedule"] = schedule_for(text, beijing=True)
        return hints
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
