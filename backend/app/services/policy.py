from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from urllib.parse import urlsplit

MAX_RUN_COST_USD = 0.15
MIN_CLEAN_RUNS_FOR_L2 = 3

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s().\-]{7,}\d)(?!\d)")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_ID_RE = re.compile(r"\b\d{17}[\dXx]\b")
_LONG_DIGITS_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_URL_RE = re.compile(r"https?://[^\s)\]\"'<>]+", re.IGNORECASE)


def _is_owner_alias(recipient: str) -> bool:
    return recipient.strip().lower() in {"owner", "me", "self"}


def _is_valid_email(value: str) -> bool:
    return bool(_EMAIL_RE.fullmatch(value.strip()))


def domain_matches(host: str, pattern: str) -> bool:
    """Return True when host equals pattern or is a subdomain of pattern."""

    host = host.strip().lower().rstrip(".")
    pattern = pattern.strip().lower().rstrip(".")
    pattern = pattern.removeprefix("*.")
    if not host or not pattern:
        return False
    return host == pattern or host.endswith("." + pattern)


def find_blocked_domain(host: str, blocked_domains: list[str] | tuple[str, ...]) -> str | None:
    for pattern in blocked_domains:
        if domain_matches(host, pattern):
            return pattern
    return None


def extract_domains_from_text(text: str) -> list[str]:
    domains: list[str] = []
    for match in _URL_RE.findall(text or ""):
        try:
            host = (urlsplit(match).hostname or "").lower().rstrip(".")
        except ValueError:
            continue
        if host and host not in domains:
            domains.append(host)
    return domains


def detect_pii(text: str) -> list[str]:
    """Return the kinds of PII found in text (empty list when none)."""

    found: list[str] = []
    if not text:
        return found
    if _EMAIL_RE.search(text):
        found.append("email")
    if _SSN_RE.search(text):
        found.append("ssn")
    if _ID_RE.search(text):
        found.append("national_id")
    if _LONG_DIGITS_RE.search(text):
        found.append("card_or_long_number")
    for match in _PHONE_RE.finditer(text):
        digits = re.sub(r"\D", "", match.group(0))
        if 10 <= len(digits) <= 15 and "card_or_long_number" not in found:
            found.append("phone")
            break
    return found


def mask_pii(text: str) -> str:
    """Mask PII before storing previews in traces or audit events."""

    if not text:
        return text
    masked = _EMAIL_RE.sub("[redacted-email]", text)
    masked = _SSN_RE.sub("[redacted-ssn]", masked)
    masked = _ID_RE.sub("[redacted-id]", masked)
    masked = _LONG_DIGITS_RE.sub("[redacted-number]", masked)
    return _PHONE_RE.sub("[redacted-phone]", masked)


@dataclass
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    reason: str = ""
    violations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    pii_detected: bool = False
    pii_types: list[str] = field(default_factory=list)
    masked_content: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class PolicyEngine:
    """Single outbound decision point.

    Checks autonomy, recipient, blocked domains, PII and budget. Hard
    violations (invalid autonomy, invalid recipient, blocked domain, budget
    cap) deny the outbound action. Everything else that is not fully passing
    becomes an approval request instead of a silent send.
    """

    def check(
        self,
        *,
        autonomy_level: int,
        recipient: str,
        owner_only: bool = True,
        blocked_domains: list[str] | tuple[str, ...] | None = None,
        content: str | None = None,
        source_domains: list[str] | tuple[str, ...] | None = None,
        estimated_cost_usd: float = 0.0,
        max_cost_usd: float = MAX_RUN_COST_USD,
        degraded: bool = False,
        prior_clean_runs: int | None = None,
    ) -> PolicyDecision:
        violations: list[str] = []
        reasons: list[str] = []
        warnings: list[str] = []
        blocked = list(blocked_domains or [])

        if autonomy_level not in (0, 1, 2):
            violations.append(f"unsupported autonomy level: {autonomy_level}")
        if (
            autonomy_level == 2
            and owner_only
            and prior_clean_runs is not None
            and prior_clean_runs < MIN_CLEAN_RUNS_FOR_L2
        ):
            reasons.append(
                f"L2 requires {MIN_CLEAN_RUNS_FOR_L2} clean runs "
                f"(currently {prior_clean_runs})"
            )

        recipient_value = (recipient or "").strip()
        recipient_is_owner = _is_owner_alias(recipient_value)
        recipient_domain: str | None = None
        if not recipient_value:
            violations.append("recipient is required")
        elif recipient_is_owner:
            pass
        elif _is_valid_email(recipient_value):
            recipient_domain = recipient_value.rsplit("@", 1)[1].lower().rstrip(".")
        else:
            violations.append(f"invalid recipient: {recipient_value}")

        if recipient_domain:
            matched = find_blocked_domain(recipient_domain, blocked)
            if matched:
                violations.append(f"blocked recipient domain: {matched}")

        source_list = [str(item).strip().lower().rstrip(".") for item in (source_domains or [])]
        content_domains = extract_domains_from_text(content or "")
        for host in [*source_list, *content_domains]:
            if not host:
                continue
            matched = find_blocked_domain(host, blocked)
            if matched and f"blocked domain: {matched}" not in violations:
                violations.append(f"blocked domain: {matched}")

        try:
            cost = float(estimated_cost_usd)
        except (TypeError, ValueError):
            cost = 0.0
            violations.append("estimated_cost_usd must be numeric")
        if cost < 0:
            violations.append("estimated_cost_usd cannot be negative")
        if max_cost_usd < 0:
            violations.append("max_cost_usd cannot be negative")
        elif cost > max_cost_usd:
            violations.append(f"budget exceeded: ${cost:.4f} > ${max_cost_usd:.4f}")
        elif max_cost_usd > 0 and cost >= 0.8 * max_cost_usd:
            warnings.append("cost is above 80% of the run cap")

        pii_types = detect_pii(content or "")
        pii_detected = bool(pii_types)
        if pii_detected:
            reasons.append("PII detected: human approval required")
        if degraded:
            reasons.append("degraded run: human approval required")

        is_l2_owner = autonomy_level == 2 and owner_only and recipient_is_owner
        if autonomy_level in (0, 1):
            reasons.append(f"autonomy L{autonomy_level} requires human approval")
        elif autonomy_level == 2 and not owner_only:
            reasons.append("external recipient requires human approval")
        elif autonomy_level == 2 and owner_only and not recipient_is_owner:
            reasons.append("owner-only L2 requires the owner recipient")

        if violations:
            reason = "; ".join(dict.fromkeys([*violations, *reasons]))
            return PolicyDecision(
                allowed=False,
                requires_approval=False,
                reason=reason,
                violations=list(dict.fromkeys(violations)),
                warnings=warnings,
                pii_detected=pii_detected,
                pii_types=pii_types,
                masked_content=mask_pii(content) if content is not None else None,
            )

        if is_l2_owner and not reasons:
            return PolicyDecision(
                allowed=True,
                requires_approval=False,
                reason="L2 owner-only auto-delivery",
                warnings=warnings,
                pii_detected=pii_detected,
                pii_types=pii_types,
                masked_content=mask_pii(content) if content is not None else None,
            )

        unique_reasons = list(dict.fromkeys(reasons)) or ["human approval required"]
        return PolicyDecision(
            allowed=True,
            requires_approval=True,
            reason="; ".join(unique_reasons),
            warnings=warnings,
            pii_detected=pii_detected,
            pii_types=pii_types,
            masked_content=mask_pii(content) if content is not None else None,
        )
