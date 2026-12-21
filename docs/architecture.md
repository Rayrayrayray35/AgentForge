# AgentForge Architecture

## 1. Scope

AgentForge is a **natural-language studio for recurring briefing agents**:

1. A non-technical user describes a recurring briefing in plain English.
2. Builder Agent extracts slots, classifies the pattern, and drafts a versioned **Agent Spec**.
3. Spec Validator checks the spec against schema, the closed six-tool catalogue, policy fields, and cost bounds.
4. At run time, Scheduler fires due specs, Run Orchestrator executes a bounded plan, Tool Gateway calls only declared tools, Policy Engine decides whether approval is required, and Approval/Delivery sends only after an explicit human approval (except the allowed L2 owner path).

> **INV-1**: No outbound action may occur unless a pinned, validated spec version, a passing policy check, and (except at L2 to the owner) an explicit human approval are present in the trace.

## 2. Design-time vs run-time

```mermaid
flowchart LR
  subgraph Design[Design time]
    U[User] --> API[Studio API]
    API --> B[Builder Agent]
    B --> V[Spec Validator]
    V --> S[(Spec Store\nversioned / immutable)]
  end

  subgraph Run[Run time]
    SCH[Scheduler] --> Q[(Redis queue)]
    Q --> O[Run Orchestrator]
    O --> TG[Tool Gateway]
    TG --> T[(Six typed tools)]
    O --> PE[Policy Engine]
    PE --> A[Approval / Delivery]
    A --> OUT[Outbound delivery]
    O --> AU[(Audit / Cost / Trace)]
  end

  S -. pinned spec version .-> O
  A -. approval record .-> AU
```

- The **specification** is the only design-time object that crosses into run time.
- Run time can never modify the spec; a run pins a `spec_version`.
- The UI can be slow, the orchestrator can be wrong, a tool can be hostile, and the database can be unavailable; the layering keeps those failures separate.

## 3. Logical components

| Component | Responsibility | Failure behaviour |
|---|---|---|
| Studio API | Auth, spec CRUD, run history, approvals, cost dashboard | Typed error; never partially persist a spec |
| Builder Agent | Slot extraction, pattern classification, prompt rendering, spec synthesis | Refuse out-of-family requests with explanation |
| Spec Validator | Schema, tool membership, reachability, policy, cost estimate | Field-level errors; invalid spec never stored |
| Scheduler | Fire due runs once, enforce idempotency, single leader | Duplicate tick ignored; no duplicate delivery |
| Run Orchestrator | Plan ≤8 steps, call ≤6 tools, retry ≤2, deterministic diff, synthesise cited digest | Degrade or fail with classified reason |
| Tool Gateway | Six typed tools, allowlist, SSRF guard, rate/time limits | Hostile URL dropped as security event |
| Policy Engine | Autonomy level, recipients, blocked domains, PII, budget | Anything not fully passing becomes approval request |
| Approval / Delivery | Single-use 24 h preview, exactly-once send | Three retries then `delivery_failed`; never "delivered" |
| Audit / Cost / Trace | Immutable events, per-run ledger, one trace ID per run | Append-only; 90-day default retention |

## 4. Closed tool catalogue

The run time can only call these six typed tools. There is no generic HTTP or code-execution connector.

| Tool | Purpose | Notes |
|---|---|---|
| `search_web` | Search for candidate sources | Domain/allowlist constraints |
| `fetch_page` | Fetch a page and extract readable text | HTTPS only, SSRF guard |
| `read_feed` | Read RSS/Atom feed entries | No arbitrary URL following |
| `parse_document` | Extract text/structure from an uploaded/known document | Size/type limits |
| `diff_snapshot` | Compare current vs previous snapshot | Deterministic, no LLM |
| `send_digest` | Send the final digest | Always behind approval/policy gate |

## 5. Bounded run loop

```text
Plan → Act (tool call) → Observe → re-plan ... → deterministic diff → summarise → policy → approval → delivery
```

Hard bounds from the design baseline:

- ≤ 8 steps
- ≤ 6 tool calls
- ≤ 2 retries
- ≤ 180 s
- one `trace_id` per run
- append-only audit events
- `awaiting_approval` is an active, non-terminal state
- terminal states include `failed` and `budget_stopped`

## 6. Deployment (target)

```mermaid
flowchart TB
  Browser[React SPA] --> CDN[CDN / static]
  Browser --> API[api container]
  API --> PG[(PostgreSQL)]
  API --> Redis[(Redis)]
  API --> S3[(S3-compatible store)]
  SCH[scheduler container] --> Redis
  Redis --> W[worker container]
  W --> PG
  W --> S3
  W --> Egress[Egress proxy]
  Egress --> Ext[External providers]
```

- `api`: 2 replicas, stateless.
- `worker`: 1–3 replicas, stateless, one run at a time.
- `scheduler`: 1 replica, leader-elected.
- `Redis`: queue + idempotency keys.
- `PostgreSQL`: users, specs, runs, audit, cost ledger.
- `S3`: snapshots, traces, uploaded PDFs.
- `Egress proxy`: allowlist, DNS resolution, SSRF checks, HTTPS only.

## 7. Tech stack

| Layer | Choice |
|---|---|
| Front end | React SPA + TypeScript |
| Back end | Python 3.12 + FastAPI + Pydantic |
| Agent runtime | Typed Tool Gateway + bounded plan loop |
| Model access | One provider adapter, model-agnostic prompts |
| Queue / scheduling | Redis queue + leader-elected scheduler |
| Database | PostgreSQL |
| Blob storage | S3-compatible object store |
| Observability | Structured logs + metrics + one trace ID per run |
| Evaluation | 60-item golden set + offline CI checks |

## 8. Open design questions

1. Which LLM provider adapter is used for the first demo? (Keep the interface provider-agnostic.)
2. How are source snapshots keyed for deterministic diff? (`source_id + fetched_at + content_hash`)
3. What is the minimal approval UI state model? (`pending`, `approved`, `rejected`, `expired`, `delivery_failed`)
4. Which fields are PII and how are they masked before audit storage?
