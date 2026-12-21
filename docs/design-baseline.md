# Design Baseline (from SAD Assignment 2, Part II)

This repository implements the AgentForge design baseline from the SAD course project. The original document is available at `docs/reference/AgentForge_SDD_PartII.docx`; this file is a concise implementation-facing summary.

## 1. Problem

A user wants a recurring, inspectable briefing from a small, known set of sources. The system is not a general-purpose agent factory; it is a bounded studio that optimises for **trustworthiness of the briefing**, not maximum tool coverage.

## 2. Scope and invariants

- Recurring briefing agents only.
- Closed six-tool catalogue: `search_web`, `fetch_page`, `read_feed`, `parse_document`, `diff_snapshot`, `send_digest`.
- Human approval gate on every outbound action.
- Design time produces an immutable, versioned spec; run time executes the pinned version and cannot modify it.
- **INV-1**: no outbound action without pinned spec + passing policy check + explicit human approval (except the defined L2 owner path).

## 3. Key architecture decisions

| ID | Decision | Why |
|---|---|---|
| ADR-01 | Closed six-tool catalogue, no generic HTTP/code execution | Bounds SSRF, cost, and attack surface; makes tool use auditable |
| ADR-02 | Separate design-time and run-time paths | The spec is the only object crossing the boundary; run time cannot silently change behaviour |
| ADR-03 | Builder Agent cannot execute tools or deliver | Design-time assistant drafts; execution is a separate, pinned run |
| ADR-04 | One Policy Engine as the single outbound decision point | One place to enforce autonomy, recipients, blocked domains, PII, budget |
| ADR-05 | Closed typed Tool Gateway | Validation, rate/time limits, SSRF protection; no generic connector |
| ADR-06 | Bounded run loop (≤8 steps, ≤6 tool calls, ≤2 retries, 180 s) | Inspectable and testable; prevents runaway agent loops |
| ADR-07 | Deterministic diff before LLM summarisation | Grounding and change detection do not depend on model judgement |
| ADR-08 | Approval/Delivery single-use, 24 h preview, exactly-once semantics | Prevents duplicate or stale outbound actions |
| ADR-09 | Append-only audit, cost ledger, one trace ID per run | Evidence and reproducibility for every delivery |
| ADR-10 | Model adapter as an interface | Provider can change without changing spec or trace schema |

## 4. Primary data objects

- `AgentSpec`: owner, name, prompt, schedule, tools, autonomy level, version, status.
- `SpecVersion`: immutable snapshot of a validated spec.
- `Run`: pinned `spec_version`, state, `scheduled_at`, `trace_id`, cost.
- `RunStep` / `ToolCall`: bounded execution evidence.
- `Approval`: single-use preview, recipient, expiry, decision.
- `Delivery`: attempt status and provider receipt.
- `AuditEvent`: append-only event stream.
- `CostEntry`: per-run model/tool cost ledger.

## 5. Six tools

| Tool | Input | Output | Guardrail |
|---|---|---|---|
| `search_web` | query, domain constraints | candidate URLs/snippets | allowlist, result cap |
| `fetch_page` | URL | text/title/hash | HTTPS, SSRF guard, size limit |
| `read_feed` | feed URL | entries | no arbitrary following |
| `parse_document` | document ref | text/structure | type/size limit |
| `diff_snapshot` | previous/current snapshot | deterministic diff | no model call |
| `send_digest` | digest, recipients | delivery receipt | approval + policy |

## 6. Non-functional baseline

- Availability target, backup/retention, and performance budgets are in the original SDD Section 4.3.
- The implementation must preserve structured logs, trace ID propagation, and append-only audit.
- Default raw snapshot retention: 90 days; approval records: 1 year; adjust only by ADR.

## 7. Implementation status in this repo

This is a **skeleton**. The Pydantic schemas, API routes, service interfaces, tool catalogue, and frontend pages are intentionally small. Each stub has a `TODO` and maps to the team plan; no stub should be presented as a completed feature.
