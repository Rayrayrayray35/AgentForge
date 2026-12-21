from __future__ import annotations

from dataclasses import dataclass


@dataclass
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    reason: str = ""


class PolicyEngine:
    """Single outbound decision point.

    The full policy checks autonomy, recipients, blocked domains, PII and
    budget. This skeleton keeps the contract visible for the UI/runtime.
    """

    def check(self, *, autonomy_level: int, recipient: str, owner_only: bool = True) -> PolicyDecision:
        if autonomy_level >= 2 and owner_only:
            return PolicyDecision(allowed=True, requires_approval=False, reason="L2 owner-only")
        return PolicyDecision(allowed=True, requires_approval=True, reason="human approval required")
