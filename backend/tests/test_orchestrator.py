from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from app.models.schemas import AgentSpec, SpecStatus, ToolName
from app.services.audit import AuditLogger, CostLedger, TraceStore
from app.services.clock import utcnow
from app.services.delivery import ApprovalService, ApprovalStateError, DeliveryService
from app.services.orchestrator import (
    MAX_COST_USD,
    BudgetExceededError,
    RunBudget,
    RunOrchestrator,
)
from app.services.policy import PolicyEngine
from app.tools.errors import ApprovalRequiredError, ToolExecutionError
from app.tools.gateway import ToolGateway


def public_resolver(host: str) -> list[str]:
    return ["93.184.216.34"]


def make_spec(
    *,
    spec_id: str = "spec-1",
    version: int = 1,
    tools: tuple[str, ...] = ("search_web", "send_digest"),
    autonomy_level: int = 1,
    status: SpecStatus = SpecStatus.PUBLISHED,
    schedule: str = "0 8 * * *",
) -> AgentSpec:
    return AgentSpec(
        id=spec_id,
        version=version,
        status=status,
        name="AI Briefing",
        prompt="Summarize AI news",
        schedule=schedule,
        tools=[ToolName(tool) for tool in tools],
        autonomy_level=autonomy_level,
        owner_id="owner",
        created_at=utcnow(),
    )


def build(
    *,
    handlers: dict[ToolName | str, Any] | None = None,
    now: Any = None,
    max_cost_usd: float = MAX_COST_USD,
) -> SimpleNamespace:
    clock = now or (lambda: datetime(2026, 1, 1, 8, 0, tzinfo=UTC))
    audit = AuditLogger()
    ledger = CostLedger()
    traces = TraceStore()
    policy = PolicyEngine()
    gateway = ToolGateway(
        resolver=public_resolver,
        handlers=handlers,
        audit=audit,
        cost_ledger=ledger,
        now=clock,
    )
    approvals = ApprovalService(audit=audit, now=clock)
    delivery = DeliveryService(
        gateway=gateway,
        policy=policy,
        approvals=approvals,
        audit=audit,
        cost_ledger=ledger,
        trace_store=traces,
        now=clock,
        retry_delay_seconds=0,
    )
    orchestrator = RunOrchestrator(
        gateway=gateway,
        policy=policy,
        approvals=approvals,
        delivery=delivery,
        audit=audit,
        cost_ledger=ledger,
        trace_store=traces,
        now=clock,
        max_cost_usd=max_cost_usd,
        retry_delay_seconds=0,
        sleep=lambda seconds: None,
    )
    return SimpleNamespace(
        audit=audit,
        ledger=ledger,
        traces=traces,
        policy=policy,
        gateway=gateway,
        approvals=approvals,
        delivery=delivery,
        orchestrator=orchestrator,
    )


def test_first_delivery_queues_awaiting_approval_and_leaves_trace() -> None:
    components = build()
    spec = make_spec(tools=("search_web", "send_digest"), autonomy_level=1)
    result = components.orchestrator.run(spec, run_id="run-1", trace_id="trace-1")

    assert result["state"] == "awaiting_approval"
    assert result["spec_id"] == "spec-1"
    assert result["spec_version"] == 1
    assert result["steps"] == 2
    assert result["tool_calls"] == 1
    assert result["cost_usd"] == pytest.approx(0.02)
    assert result["approval_id"] is not None
    assert result["approval"]["status"] == "pending"

    trace = components.traces.get("trace-1")
    assert trace is not None
    assert trace["spec_version"] == 1
    assert trace["state"] == "awaiting_approval"
    assert trace["tool_call_count"] == 1
    assert [call["tool"] for call in trace["tool_calls"]] == ["search_web"]
    assert trace["cost_usd"] == pytest.approx(0.02)
    assert trace["approval"]["id"] == result["approval_id"]
    assert trace["policy"]["requires_approval"] is True
    assert trace["policy"]["allowed"] is True
    assert trace["digest_preview"]

    calls = components.gateway.calls_for("trace-1")
    assert [call["tool"] for call in calls] == ["search_web"]
    assert components.ledger.total_for("trace-1") == pytest.approx(0.02)

    events = [item["event"] for item in components.audit.events_for("trace-1")]
    assert "run.started" in events
    assert "tool.called" in events
    assert "policy.evaluated" in events
    assert "run.awaiting_approval" in events
    assert "run.paused" in events
    assert "run.finished" not in events


def test_no_approval_means_no_send_digest_call() -> None:
    sent: list[dict[str, Any]] = []
    components = build(
        handlers={
            ToolName.SEND_DIGEST: lambda args: sent.append(args)
            or {"message_id": "m-1"}
        }
    )
    spec = make_spec(tools=("search_web", "send_digest"), autonomy_level=1)
    result = components.orchestrator.run(spec, run_id="run-1", trace_id="trace-1")

    assert result["state"] == "awaiting_approval"
    assert sent == []
    assert [call["tool"] for call in components.gateway.calls_for("trace-1")] == [
        "search_web"
    ]

    with pytest.raises(ApprovalRequiredError):
        components.gateway.call(
            ToolName.SEND_DIGEST,
            {"digest": "hello", "recipients": ["owner"]},
            trace_id="trace-1",
            policy_decision=components.policy.check(
                autonomy_level=1, recipient="owner", content="hello"
            ),
        )
    assert sent == []


def test_approve_delivers_exactly_once() -> None:
    sent: list[dict[str, Any]] = []
    components = build(
        handlers={
            ToolName.SEND_DIGEST: lambda args: sent.append(args)
            or {"message_id": "m-1", "recipients": args["recipients"]}
        }
    )
    spec = make_spec(tools=("search_web", "send_digest"), autonomy_level=1)
    result = components.orchestrator.run(spec, run_id="run-1", trace_id="trace-1")
    approval_id = result["approval_id"]

    components.approvals.approve(approval_id)
    delivery = components.delivery.deliver(approval_id)
    assert delivery.success is True
    assert delivery.status == "sent"
    assert delivery.attempts == 1
    assert delivery.receipt is not None
    assert delivery.receipt["message_id"] == "m-1"
    assert len(sent) == 1

    send_calls = [
        call
        for call in components.gateway.calls_for("trace-1")
        if call["tool"] == "send_digest"
    ]
    assert len(send_calls) == 1
    assert components.ledger.total_for("trace-1") == pytest.approx(0.025)
    trace = components.traces.get("trace-1")
    assert trace is not None
    assert trace["delivery"]["status"] == "sent"
    assert trace["delivery"]["receipt"]["message_id"] == "m-1"

    with pytest.raises(ApprovalStateError):
        components.delivery.deliver(approval_id)
    assert len(sent) == 1
    approval = components.approvals.get(approval_id)
    assert approval.status == "approved"
    assert approval.used_at is not None


def test_delivery_retries_transient_errors_but_remains_exactly_once() -> None:
    attempts = {"count": 0}

    def flaky(args: dict[str, Any]) -> dict[str, Any]:
        attempts["count"] += 1
        if attempts["count"] < 2:
            raise ToolExecutionError("temporary outage", transient=True)
        return {"message_id": "m-retry"}

    components = build(handlers={ToolName.SEND_DIGEST: flaky})
    spec = make_spec(tools=("search_web", "send_digest"), autonomy_level=1)
    result = components.orchestrator.run(spec, run_id="run-1", trace_id="trace-1")
    approval_id = result["approval_id"]
    components.approvals.approve(approval_id)

    delivery = components.delivery.deliver(approval_id)
    assert delivery.success is True
    assert delivery.attempts == 2
    assert attempts["count"] == 2

    with pytest.raises(ApprovalStateError):
        components.delivery.deliver(approval_id)
    assert attempts["count"] == 2


def test_delivery_exhausts_retries_and_marks_failed() -> None:
    attempts = {"count": 0}

    def always_fails(args: dict[str, Any]) -> dict[str, Any]:
        attempts["count"] += 1
        raise ToolExecutionError("permanent-ish outage", transient=True)

    components = build(handlers={ToolName.SEND_DIGEST: always_fails})
    spec = make_spec(tools=("search_web", "send_digest"), autonomy_level=2)
    result = components.orchestrator.run(spec, run_id="run-1", trace_id="trace-1", prior_clean_runs=3)

    assert result["state"] == "delivery_failed"
    assert attempts["count"] == 3
    approval = components.approvals.get(result["approval_id"])
    assert approval.status == "delivery_failed"
    with pytest.raises(ApprovalStateError):
        components.delivery.deliver(result["approval_id"])
    assert attempts["count"] == 3


def test_rejected_approval_never_delivers() -> None:
    sent: list[dict[str, Any]] = []
    components = build(
        handlers={ToolName.SEND_DIGEST: lambda args: sent.append(args) or {}}
    )
    spec = make_spec(tools=("search_web", "send_digest"), autonomy_level=1)
    result = components.orchestrator.run(spec, run_id="run-1", trace_id="trace-1")
    approval_id = result["approval_id"]

    rejected = components.approvals.reject(approval_id)
    assert rejected.status == "rejected"
    with pytest.raises(ApprovalStateError):
        components.delivery.deliver(approval_id)
    assert sent == []
    assert components.gateway.calls_for("trace-1")[-1]["tool"] != "send_digest"


def test_approval_expires_after_24_hours() -> None:
    clock = [datetime(2026, 1, 1, 8, 0, tzinfo=UTC)]
    components = build(now=lambda: clock[0])
    spec = make_spec(tools=("search_web", "send_digest"), autonomy_level=1)
    result = components.orchestrator.run(spec, run_id="run-1", trace_id="trace-1")
    approval_id = result["approval_id"]

    approval = components.approvals.get(approval_id)
    assert approval.expires_at is not None
    assert approval.expires_at == clock[0] + timedelta(hours=24)

    clock[0] += timedelta(hours=23, minutes=59)
    assert components.approvals.get(approval_id).status == "pending"
    clock[0] += timedelta(minutes=2)
    assert components.approvals.get(approval_id).status == "expired"
    with pytest.raises(ApprovalStateError):
        components.delivery.deliver(approval_id)


def test_l2_owner_only_auto_delivers_through_policy_gate() -> None:
    components = build()
    spec = make_spec(tools=("search_web", "send_digest"), autonomy_level=2)
    result = components.orchestrator.run(
        spec, run_id="run-1", trace_id="trace-1", prior_clean_runs=3
    )

    assert result["state"] == "delivered"
    assert result["tool_calls"] == 2
    assert result["cost_usd"] == pytest.approx(0.025)
    assert result["approval"]["status"] == "approved"
    assert result["approval"]["used_at"] is not None
    assert result["trace"]["delivery"]["status"] == "sent"
    calls = components.gateway.calls_for("trace-1")
    assert [call["tool"] for call in calls] == ["search_web", "send_digest"]


def test_l2_external_recipient_still_requires_approval() -> None:
    components = build()
    spec = make_spec(tools=("search_web", "send_digest"), autonomy_level=2)
    result = components.orchestrator.run(
        spec,
        run_id="run-1",
        trace_id="trace-1",
        recipient="external@example.org",
        owner_only=False,
    )
    assert result["state"] == "awaiting_approval"
    assert result["approval"]["status"] == "pending"
    assert [call["tool"] for call in components.gateway.calls_for("trace-1")] == [
        "search_web"
    ]

    owner_only_external = components.orchestrator.run(
        spec,
        run_id="run-2",
        trace_id="trace-2",
        recipient="external@example.org",
        owner_only=True,
    )
    assert owner_only_external["state"] == "awaiting_approval"


def test_pii_is_masked_in_preview_and_outbound_digest() -> None:
    sent: list[dict[str, Any]] = []

    def search(args: dict[str, Any]) -> dict[str, Any]:
        return {
            "query": args["query"],
            "results": [
                {
                    "title": "Contact",
                    "url": "https://example.com/contact",
                    "snippet": "Reach alice@example.com for details",
                }
            ],
        }

    def send(args: dict[str, Any]) -> dict[str, Any]:
        sent.append(args)
        return {"message_id": "m-pii"}

    components = build(
        handlers={ToolName.SEARCH_WEB: search, ToolName.SEND_DIGEST: send}
    )
    spec = make_spec(tools=("search_web", "send_digest"), autonomy_level=2)
    result = components.orchestrator.run(spec, run_id="run-1", trace_id="trace-1")

    assert result["state"] == "awaiting_approval"
    approval = components.approvals.get(result["approval_id"])
    assert "alice@example.com" not in approval.preview
    assert "[redacted-email]" in approval.preview
    assert sent == []

    components.approvals.approve(approval.id)
    delivery = components.delivery.deliver(approval.id)
    assert delivery.success is True
    assert len(sent) == 1
    assert "alice@example.com" not in sent[0]["digest"]
    assert "[redacted-email]" in sent[0]["digest"]


def test_policy_denial_stops_run_without_creating_approval() -> None:
    components = build()
    spec = make_spec(tools=("search_web", "send_digest"), autonomy_level=1)
    result = components.orchestrator.run(
        spec,
        run_id="run-1",
        trace_id="trace-1",
        recipient="user@blocked.example",
        blocked_domains=["blocked.example"],
    )
    assert result["state"] == "failed"
    assert result["approval"] is None
    assert result["approval_id"] is None
    assert "blocked recipient domain" in result["error"]
    trace = components.traces.get("trace-1")
    assert trace is not None
    assert trace["policy"]["allowed"] is False
    assert trace["policy"]["violations"]
    assert [call["tool"] for call in components.gateway.calls_for("trace-1")] == [
        "search_web"
    ]


def test_hostile_tool_url_degrades_run_and_requires_approval() -> None:
    def search(args: dict[str, Any]) -> dict[str, Any]:
        return {
            "query": args["query"],
            "results": [
                {
                    "title": "Hostile",
                    "url": "https://127.0.0.1/admin",
                    "snippet": "internal admin",
                }
            ],
        }

    components = build(handlers={ToolName.SEARCH_WEB: search})
    spec = make_spec(
        tools=("search_web", "fetch_page", "send_digest"), autonomy_level=2
    )
    result = components.orchestrator.run(spec, run_id="run-1", trace_id="trace-1")

    assert result["state"] == "awaiting_approval"
    assert result["trace"]["policy"]["requires_approval"] is True
    assert "degraded run" in result["approval"]["policy_reason"]
    calls = components.gateway.calls_for("trace-1")
    assert [call["tool"] for call in calls] == ["search_web", "fetch_page"]
    assert calls[1]["status"] == "blocked"
    assert "send_digest" not in [call["tool"] for call in calls]
    events = [item["event"] for item in components.audit.events_for("trace-1")]
    assert "run.degraded" in events


def test_retry_budget_caps_transient_failures_at_two_retries() -> None:
    attempts = {"count": 0}

    def flaky(args: dict[str, Any]) -> dict[str, Any]:
        attempts["count"] += 1
        raise ToolExecutionError("temporary", transient=True)

    components = build(handlers={ToolName.SEARCH_WEB: flaky})
    spec = make_spec(tools=("search_web", "send_digest"), autonomy_level=1)
    result = components.orchestrator.run(spec, run_id="run-1", trace_id="trace-1")

    assert result["state"] == "failed"
    assert "retry budget exceeded" in result["error"]
    assert attempts["count"] == 3
    assert result["tool_calls"] == 3
    assert result["trace"]["budget"]["retries"] == 2


def test_cost_budget_precheck_and_step_budget() -> None:
    components = build(max_cost_usd=0.03)
    spec = make_spec(
        tools=("search_web", "fetch_page", "send_digest"), autonomy_level=1
    )
    precheck = components.orchestrator.run(spec, run_id="run-1", trace_id="trace-1")
    assert precheck["state"] == "budget_stopped"
    assert "cost budget exceeded" in precheck["error"]
    assert components.gateway.calls_for("trace-1") == []

    budget = RunBudget(
        max_steps=1,
        max_cost_usd=0.15,
        now=lambda: datetime(2026, 1, 1, 8, 0, tzinfo=UTC),
    )
    stepped = build().orchestrator.run(
        spec, run_id="run-2", trace_id="trace-2", budget=budget
    )
    assert stepped["state"] == "budget_stopped"
    assert stepped["steps"] == 1
    assert stepped["tool_calls"] == 1
    assert "step budget exceeded" in stepped["error"]


def test_run_budget_enforces_deadline_and_tool_limits() -> None:
    clock = [datetime(2026, 1, 1, 8, 0, tzinfo=UTC)]
    budget = RunBudget(max_steps=1, max_tool_calls=1, max_seconds=180, now=lambda: clock[0])
    budget.charge_step()
    budget.charge_tool_call()
    with pytest.raises(BudgetExceededError) as tool_exc:
        budget.charge_tool_call()
    assert tool_exc.value.state.value == "budget_stopped"
    with pytest.raises(BudgetExceededError) as step_exc:
        budget.charge_step()
    assert step_exc.value.state.value == "budget_stopped"

    clock[0] += timedelta(seconds=180)
    with pytest.raises(BudgetExceededError) as deadline_exc:
        budget.check_deadline()
    assert deadline_exc.value.state.value == "failed"

    with pytest.raises(ValueError):
        budget.ensure_cost(-0.01)
    with pytest.raises(BudgetExceededError) as cost_exc:
        budget.ensure_cost(0.2)
    assert cost_exc.value.state.value == "budget_stopped"


def test_spec_without_send_digest_and_missing_spec_fail() -> None:
    components = build()
    no_send = make_spec(tools=("search_web",), autonomy_level=1)
    result = components.orchestrator.run(no_send, run_id="run-1", trace_id="trace-1")
    assert result["state"] == "failed"
    assert "send_digest" in result["error"]
    assert result["approval"] is None

    missing = components.orchestrator.run("missing", 1, "trace-2", run_id="run-2")
    assert missing["state"] == "failed"
    assert "spec not found" in missing["error"]
    assert components.gateway.calls_for("trace-2") == []

    draft = make_spec(status=SpecStatus.DRAFT)
    draft_result = components.orchestrator.run(
        draft, run_id="run-3", trace_id="trace-3"
    )
    assert draft_result["state"] == "failed"
    assert "not published" in draft_result["error"]
