# ADR-001: Closed six-tool catalogue

## Status

Accepted

## Context

A general-purpose agent with arbitrary HTTP or code execution has an unbounded attack surface, unbounded cost, and no stable way to explain what it did. AgentForge is a recurring briefing studio, not a general automation platform.

## Decision

The run time can call only six typed tools: `search_web`, `fetch_page`, `read_feed`, `parse_document`, `diff_snapshot`, `send_digest`. There is no generic HTTP connector or code execution. The catalogue is versioned and checked by Spec Validator; Tool Gateway validates arguments and enforces limits.

## Consequences

- Positive: SSRF surface is bounded; cost and latency are predictable; tool use is auditable; evaluation can enumerate expected tools.
- Negative: new source types require a catalogue change and a migration note; users cannot connect arbitrary services.
- Change rule: adding/removing a tool is a one-in-one-out decision documented by ADR and trace-schema update.
