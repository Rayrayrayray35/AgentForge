from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, computed_field


class ToolName(str, Enum):
    SEARCH_WEB = "search_web"
    FETCH_PAGE = "fetch_page"
    READ_FEED = "read_feed"
    PARSE_DOCUMENT = "parse_document"
    DIFF_SNAPSHOT = "diff_snapshot"
    SEND_DIGEST = "send_digest"


class SpecStatus(str, Enum):
    DRAFT = "draft"
    VALIDATED = "validated"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class RunState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"
    DELIVERY_FAILED = "delivery_failed"
    FAILED = "failed"
    BUDGET_STOPPED = "budget_stopped"


class SpecDraft(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=1, max_length=500)
    schedule: str = Field(default="0 8 * * *", description="Five-field Cron expression in UTC")
    news_mode: Literal["offline", "online"] = "offline"
    search_mode: Literal["free", "ai", "hybrid"] = "free"
    search_depth: Literal["turbo", "max", "agent"] = "turbo"
    news_query: str = Field(default="", max_length=80)
    news_days: Literal[1, 3, 7, 30] = 7
    news_limit: int = Field(default=5, ge=1, le=8)
    use_ai: bool = True
    language: Literal["zh", "en"] = "zh"
    brief_style: Literal["standard", "short", "analysis"] = "standard"
    ranking: Literal["recent", "popular", "authority", "combined"] = "recent"
    tools: list[ToolName] = Field(default_factory=list)
    autonomy_level: int = Field(default=1, ge=0, le=2)
    owner_id: str = "owner"


class AgentSpec(SpecDraft):
    @computed_field
    @property
    def estimated_cost_usd(self) -> float:
        from app.tools.gateway import TOOL_COSTS_USD
        return round(sum(TOOL_COSTS_USD[t] for t in self.tools), 6)

    id: str
    version: int = 1
    status: SpecStatus = SpecStatus.DRAFT
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ValidationResult(BaseModel):
    valid: bool
    estimated_cost_usd: float = 0
    field_errors: dict[str, str] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)


class Run(BaseModel):
    id: str
    spec_id: str
    spec_version: int
    state: RunState = RunState.QUEUED
    scheduled_at: datetime | None = None
    trace_id: str
    steps: int = 0
    tool_calls: int = 0
    cost_usd: float = 0.0
    approval_id: str | None = None
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class Approval(BaseModel):
    id: str
    run_id: str
    status: str = "pending"
    content_hash: str = ""
    preview: str = ""
    recipient: str = "owner"
    policy_reason: str = ""
    expires_at: datetime | None = None
    used_at: datetime | None = None


class ToolCall(BaseModel):
    tool: ToolName
    args: dict[str, Any] = Field(default_factory=dict)
    status: str = "requested"
    latency_ms: int | None = None
    cost_usd: float | None = None
