from __future__ import annotations

import time
from datetime import timedelta

import pytest

from app.models.schemas import Approval, ToolName
from app.services.clock import utcnow
from app.services.policy import PolicyDecision, PolicyEngine
from app.tools.errors import (
    ApprovalRequiredError,
    PolicyDeniedError,
    SSRFError,
    ToolNotAllowedError,
    ToolRateLimitError,
    ToolSecurityError,
    ToolTimeoutError,
    ToolValidationError,
)
from app.tools.gateway import ToolGateway
from app.tools.ssrf import validate_redirect, validate_url


def public_resolver(host: str) -> list[str]:
    return ["93.184.216.34"]


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/",
        "ftp://example.com/",
        "file:///etc/passwd",
        "https://user:pass@example.com/",
        "https://example.com:8443/",
        "https://localhost/",
        "https://localhost./",
        "https://127.0.0.1/",
        "https://10.0.0.1/",
        "https://172.16.0.1/",
        "https://192.168.1.1/",
        "https://169.254.169.254/",
        "https://100.64.0.1/",
        "https://0.0.0.0/",
        "https://[::1]/",
        "https://[::ffff:127.0.0.1]/",
        "https://[fe80::1]/",
        "https://[fc00::1]/",
        "https://example.local/",
        "https://service.internal/",
        "https://printer.lan/",
        "https://2130706433/",
        "https://0177.0.0.1/",
        "https://0x7f000001/",
        "https://example.com/ path",
        "https://example.com/\n",
        "",
    ],
)
def test_validate_url_rejects_hostile_corpus(url: str) -> None:
    with pytest.raises(SSRFError):
        validate_url(url, resolver=public_resolver)


def test_validate_url_accepts_public_https() -> None:
    assert (
        validate_url("https://example.com/article", resolver=public_resolver)
        == "https://example.com/article"
    )


def test_validate_url_rejects_private_or_mixed_dns_answers() -> None:
    with pytest.raises(SSRFError):
        validate_url("https://example.com/", resolver=lambda host: ["10.0.0.5"])
    with pytest.raises(SSRFError):
        validate_url(
            "https://example.com/",
            resolver=lambda host: ["93.184.216.34", "127.0.0.1"],
        )
    with pytest.raises(SSRFError):
        validate_url("https://example.com/", resolver=lambda host: [])
    with pytest.raises(SSRFError):
        validate_url(
            "https://example.com/",
            resolver=lambda host: (_ for _ in ()).throw(OSError("dns down")),
        )


def test_validate_url_enforces_allowlist_and_blocked_domains() -> None:
    assert (
        validate_url(
            "https://news.example.com/",
            allowed_domains=["example.com"],
            resolver=public_resolver,
        )
        == "https://news.example.com/"
    )
    assert (
        validate_url(
            "https://news.example.com/",
            allowed_domains=["*.example.com"],
            resolver=public_resolver,
        )
        == "https://news.example.com/"
    )
    with pytest.raises(SSRFError):
        validate_url(
            "https://other.org/",
            allowed_domains=["example.com"],
            resolver=public_resolver,
        )
    with pytest.raises(SSRFError):
        validate_url(
            "https://news.example.com/",
            blocked_domains=["example.com"],
            resolver=public_resolver,
        )


def test_validate_redirect_revalidates_target() -> None:
    assert (
        validate_redirect("https://example.com/next", resolver=public_resolver)
        == "https://example.com/next"
    )
    with pytest.raises(SSRFError):
        validate_redirect("https://127.0.0.1/admin", resolver=public_resolver)


def test_gateway_rejects_unknown_tools_and_arguments() -> None:
    gateway = ToolGateway(resolver=public_resolver)
    with pytest.raises(ToolNotAllowedError):
        gateway.call("shell", {"cmd": "whoami"}, trace_id="t")
    with pytest.raises(ToolValidationError):
        gateway.call(ToolName.SEARCH_WEB, {"query": "x", "extra": 1}, trace_id="t")
    with pytest.raises(ToolValidationError):
        gateway.call(ToolName.SEARCH_WEB, {"query": ""}, trace_id="t")
    with pytest.raises(ToolValidationError):
        gateway.call(ToolName.SEND_DIGEST, {"digest": "x", "recipients": []}, trace_id="t")


def test_gateway_blocks_ssrf_before_handler_runs() -> None:
    called: list[dict[str, object]] = []
    gateway = ToolGateway(
        resolver=lambda host: ["10.0.0.5"],
        handlers={ToolName.FETCH_PAGE: lambda args: called.append(args) or {}},
    )
    with pytest.raises(SSRFError):
        gateway.call(ToolName.FETCH_PAGE, {"url": "https://example.com/"}, trace_id="t")
    assert called == []
    calls = gateway.calls_for("t")
    assert len(calls) == 1
    assert calls[0]["status"] == "blocked"


def test_gateway_search_domains_enforce_allow_and_block_lists() -> None:
    gateway = ToolGateway(
        resolver=public_resolver,
        allowed_domains=["example.com"],
        blocked_domains=["evil.com"],
    )
    result = gateway.call(ToolName.SEARCH_WEB, {"query": "ai"}, trace_id="t")
    assert result["status"] == "ok"
    assert result["observation"]["results"][0]["url"].startswith("https://example.com/")

    with pytest.raises(ToolSecurityError):
        gateway.call(
            ToolName.SEARCH_WEB,
            {"query": "ai", "domains": ["evil.com"]},
            trace_id="t",
        )
    with pytest.raises(ToolSecurityError):
        gateway.call(
            ToolName.SEARCH_WEB,
            {"query": "ai", "domains": ["other.org"]},
            trace_id="t",
        )


def test_gateway_fetch_enforces_network_policy() -> None:
    gateway = ToolGateway(resolver=public_resolver, allowed_domains=["example.com"])
    assert (
        gateway.call(
            ToolName.FETCH_PAGE, {"url": "https://news.example.com/"}, trace_id="t"
        )["status"]
        == "ok"
    )
    with pytest.raises(SSRFError):
        gateway.call(
            ToolName.FETCH_PAGE, {"url": "https://other.org/"}, trace_id="t"
        )


def test_gateway_rate_limit_and_per_run_limit() -> None:
    gateway = ToolGateway(resolver=public_resolver, rate_limit=2)
    gateway.call(ToolName.SEARCH_WEB, {"query": "one"}, trace_id="a")
    gateway.call(ToolName.SEARCH_WEB, {"query": "two"}, trace_id="b")
    with pytest.raises(ToolRateLimitError):
        gateway.call(ToolName.SEARCH_WEB, {"query": "three"}, trace_id="c")

    limited = ToolGateway(resolver=public_resolver, max_tool_calls=1)
    limited.call(
        ToolName.DIFF_SNAPSHOT,
        {"previous": "a", "current": "a", "source_id": "s"},
        trace_id="run",
    )
    with pytest.raises(ToolRateLimitError):
        limited.call(
            ToolName.DIFF_SNAPSHOT,
            {"previous": "a", "current": "b", "source_id": "s"},
            trace_id="run",
        )


def test_gateway_timeout_is_enforced() -> None:
    def slow_handler(args: dict[str, object]) -> dict[str, object]:
        time.sleep(0.2)
        return {}

    gateway = ToolGateway(
        resolver=public_resolver,
        timeout_seconds=0.05,
        handlers={ToolName.SEARCH_WEB: slow_handler},
    )
    with pytest.raises(ToolTimeoutError):
        gateway.call(ToolName.SEARCH_WEB, {"query": "slow"}, trace_id="t")
    assert gateway.calls_for("t")[0]["status"] == "timeout"


def test_gateway_send_digest_requires_approved_approval_and_policy() -> None:
    sent: list[dict[str, object]] = []
    gateway = ToolGateway(
        resolver=public_resolver,
        handlers={
            ToolName.SEND_DIGEST: lambda args: sent.append(args)
            or {"message_id": "m-1", "recipients": args["recipients"]}
        },
    )
    args = {"digest": "hello", "recipients": ["owner"]}
    policy_ok = PolicyDecision(allowed=True, requires_approval=False, reason="ok")
    future = utcnow() + timedelta(hours=1)

    with pytest.raises(ApprovalRequiredError):
        gateway.call(
            ToolName.SEND_DIGEST,
            args,
            trace_id="t",
            policy_decision=policy_ok,
        )

    pending = Approval(id="a1", run_id="r1", status="pending", expires_at=future)
    with pytest.raises(ApprovalRequiredError):
        gateway.call(
            ToolName.SEND_DIGEST,
            args,
            trace_id="t",
            approval=pending,
            policy_decision=policy_ok,
        )

    used = Approval(
        id="a2",
        run_id="r1",
        status="approved",
        expires_at=future,
        used_at=utcnow(),
    )
    with pytest.raises(ApprovalRequiredError):
        gateway.call(
            ToolName.SEND_DIGEST,
            args,
            trace_id="t",
            approval=used,
            policy_decision=policy_ok,
        )

    expired = Approval(
        id="a3",
        run_id="r1",
        status="approved",
        expires_at=utcnow() - timedelta(seconds=1),
    )
    with pytest.raises(ApprovalRequiredError):
        gateway.call(
            ToolName.SEND_DIGEST,
            args,
            trace_id="t",
            approval=expired,
            policy_decision=policy_ok,
        )

    approved = Approval(id="a4", run_id="r1", status="approved", expires_at=future)
    with pytest.raises(PolicyDeniedError):
        gateway.call(
            ToolName.SEND_DIGEST,
            args,
            trace_id="t",
            approval=approved,
        )

    denied = PolicyEngine().check(
        autonomy_level=1,
        recipient="user@evil.example",
        content="hello",
        blocked_domains=["evil.example"],
    )
    with pytest.raises(PolicyDeniedError):
        gateway.call(
            ToolName.SEND_DIGEST,
            args,
            trace_id="t",
            approval=approved,
            policy_decision=denied,
        )

    assert sent == []
    result = gateway.call(
        ToolName.SEND_DIGEST,
        args,
        trace_id="t",
        approval=approved,
        policy_decision=policy_ok,
    )
    assert result["status"] == "ok"
    assert result["observation"]["message_id"] == "m-1"
    assert len(sent) == 1
    assert sent[0]["recipients"] == ["owner"]

    # A consumed approval is only accepted from the internal delivery path.
    with pytest.raises(ApprovalRequiredError):
        gateway.call(
            ToolName.SEND_DIGEST,
            args,
            trace_id="t",
            approval=used,
            policy_decision=policy_ok,
        )
    consumed_result = gateway.call(
        ToolName.SEND_DIGEST,
        args,
        trace_id="t-internal",
        approval=used,
        policy_decision=policy_ok,
        approval_consumed=True,
    )
    assert consumed_result["status"] == "ok"


def test_gateway_diff_snapshot_is_deterministic() -> None:
    gateway = ToolGateway(resolver=public_resolver)
    args = {"previous": "line one\nline two", "current": "line one\nline two"}
    first = gateway.call(ToolName.DIFF_SNAPSHOT, args, trace_id="one")
    gateway.begin_run("two")
    second = gateway.call(ToolName.DIFF_SNAPSHOT, args, trace_id="two")
    assert first["observation"] == second["observation"]
    assert first["observation"]["changed"] is False

    changed = gateway.call(
        ToolName.DIFF_SNAPSHOT,
        {"previous": "line one\nline two", "current": "line one\nline three"},
        trace_id="three",
    )
    assert changed["observation"]["changed"] is True
    assert "line three" in changed["observation"]["added"]
    assert "line two" in changed["observation"]["removed"]
