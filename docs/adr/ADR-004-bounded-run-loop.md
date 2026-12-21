# ADR-004: Bounded run loop

## Status

Accepted

## Context

Unbounded ReAct-style loops are hard to cost, test and explain. A recurring briefing has a small, predictable task: read a few sources, compare with a snapshot, summarise, request approval.

## Decision

Each run is bounded to at most 8 steps, 6 tool calls, 2 retries and 180 seconds. A deterministic diff is computed before LLM summarisation. The run writes a per-step trace and stops with a classified terminal state (`failed`, `budget_stopped`, etc.).

## Consequences

- Positive: predictable cost and latency; testable with a golden set; no runaway loop.
- Negative: complex research tasks may need a separate product; the limits are configuration, not promises.
- Enforcement: Run Orchestrator checks counters before every model/tool call; exceeding a bound stops the run and records the reason.
