from __future__ import annotations

from app.services.policy import (
    MAX_RUN_COST_USD,
    PolicyEngine,
    detect_pii,
    domain_matches,
    mask_pii,
)


def test_l0_and_l1_require_approval() -> None:
    policy = PolicyEngine()
    for level in (0, 1):
        decision = policy.check(autonomy_level=level, recipient="owner", content="hello")
        assert decision.allowed is True
        assert decision.requires_approval is True
        assert f"L{level}" in decision.reason


def test_l2_owner_only_auto_delivery() -> None:
    decision = PolicyEngine().check(
        autonomy_level=2,
        recipient="owner",
        owner_only=True,
        content="clean digest",
        prior_clean_runs=3,
    )
    assert decision.allowed is True
    assert decision.requires_approval is False
    assert decision.reason == "L2 owner-only auto-delivery"


def test_l2_owner_only_with_insufficient_clean_runs_requires_approval() -> None:
    policy = PolicyEngine()
    blocked = policy.check(
        autonomy_level=2,
        recipient="owner",
        owner_only=True,
        content="clean",
        prior_clean_runs=2,
    )
    assert blocked.allowed is True
    assert blocked.requires_approval is True
    assert "clean runs" in blocked.reason

    ready = policy.check(
        autonomy_level=2,
        recipient="owner",
        owner_only=True,
        content="clean",
        prior_clean_runs=3,
    )
    assert ready.allowed is True
    assert ready.requires_approval is False


def test_l2_external_recipient_requires_approval() -> None:
    policy = PolicyEngine()
    external = policy.check(
        autonomy_level=2,
        recipient="external@example.org",
        owner_only=False,
        content="clean",
    )
    assert external.allowed is True
    assert external.requires_approval is True
    assert "external recipient" in external.reason

    # owner_only must not silently auto-deliver to an arbitrary email address
    owner_only_external = policy.check(
        autonomy_level=2,
        recipient="external@example.org",
        owner_only=True,
        content="clean",
    )
    assert owner_only_external.allowed is True
    assert owner_only_external.requires_approval is True
    assert "owner recipient" in owner_only_external.reason


def test_pii_requires_approval_and_masks_preview() -> None:
    content = "Contact alice@example.com or 123-45-6789"
    assert "email" in detect_pii(content)
    assert "ssn" in detect_pii(content)
    masked = mask_pii(content)
    assert "alice@example.com" not in masked
    assert "123-45-6789" not in masked
    assert "[redacted-email]" in masked
    assert "[redacted-ssn]" in masked

    decision = PolicyEngine().check(
        autonomy_level=2,
        recipient="owner",
        owner_only=True,
        content=content,
    )
    assert decision.allowed is True
    assert decision.requires_approval is True
    assert decision.pii_detected is True
    assert "email" in decision.pii_types
    assert decision.masked_content is not None
    assert "alice@example.com" not in decision.masked_content


def test_degraded_run_requires_approval_even_for_l2_owner() -> None:
    decision = PolicyEngine().check(
        autonomy_level=2,
        recipient="owner",
        owner_only=True,
        content="clean",
        degraded=True,
    )
    assert decision.allowed is True
    assert decision.requires_approval is True
    assert "degraded" in decision.reason


def test_blocked_recipient_source_and_content_domains_are_denied() -> None:
    policy = PolicyEngine()
    blocked = ["evil.example", "*.blocked.test"]

    recipient = policy.check(
        autonomy_level=1,
        recipient="user@evil.example",
        content="clean",
        blocked_domains=blocked,
    )
    assert recipient.allowed is False
    assert any("blocked recipient domain" in item for item in recipient.violations)

    source = policy.check(
        autonomy_level=1,
        recipient="owner",
        content="clean",
        source_domains=["api.blocked.test"],
        blocked_domains=blocked,
    )
    assert source.allowed is False
    assert any("blocked domain" in item for item in source.violations)

    content = policy.check(
        autonomy_level=1,
        recipient="owner",
        content="Read more at https://sub.evil.example/post",
        blocked_domains=blocked,
    )
    assert content.allowed is False
    assert any("blocked domain" in item for item in content.violations)


def test_budget_cap_denies_and_near_cap_warns() -> None:
    policy = PolicyEngine()
    over = policy.check(
        autonomy_level=1,
        recipient="owner",
        content="clean",
        estimated_cost_usd=MAX_RUN_COST_USD + 0.01,
    )
    assert over.allowed is False
    assert any("budget exceeded" in item for item in over.violations)

    near = policy.check(
        autonomy_level=2,
        recipient="owner",
        content="clean",
        estimated_cost_usd=MAX_RUN_COST_USD * 0.9,
    )
    assert near.allowed is True
    assert near.warnings


def test_invalid_autonomy_and_recipient_are_denied() -> None:
    policy = PolicyEngine()
    assert policy.check(autonomy_level=3, recipient="owner").allowed is False
    assert policy.check(autonomy_level=1, recipient="").allowed is False
    assert policy.check(autonomy_level=1, recipient="not-an-email").allowed is False
    negative_cost = policy.check(
        autonomy_level=1, recipient="owner", estimated_cost_usd=-1.0
    )
    assert negative_cost.allowed is False


def test_domain_matches_handles_subdomains_and_wildcards() -> None:
    assert domain_matches("example.com", "example.com")
    assert domain_matches("news.example.com", "example.com")
    assert domain_matches("news.example.com", "*.example.com")
    assert not domain_matches("badexample.com", "example.com")
    assert not domain_matches("", "example.com")
