# ADR-003: Approval gate and Policy Engine

## Status

Accepted

## Context

Outbound actions are irreversible; an agent may be wrong, a source may be hostile, or the recipient may be unintended. Per-tool approvals fragment the decision and are easy to bypass.

## Decision

A single Policy Engine runs after synthesis and before delivery. It checks autonomy level, recipient, blocked domains, PII and budget. Anything not fully passing becomes an approval request. Approval is single-use, has a 24-hour preview, and is recorded in the trace.

## Consequences

- Positive: one auditable decision point; INV-1 is enforceable; delivery can never be "silently" approved.
- Negative: approval latency is part of the run; L2 owner-only auto-delivery must be explicit and logged.
- Enforcement: no delivery route bypasses Policy Engine; `send_digest` requires an approval record unless the owner-only L2 policy explicitly applies.
