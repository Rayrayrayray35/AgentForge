# Refined Design

This document records the logical, deployment, and technology design used by the Part III prototype, the rationale for the changes since Part II, and the change log.

## 1. Refined architecture at a glance

The design keeps the Part II separation between design time and run time, then narrows the implementation to a local, inspectable prototype.

```text
Design time
  User -> Studio UI -> FastAPI -> Builder Agent -> Spec Validator
                                      |
                                      v
                              versioned Spec store (SQLite checkpoint)

Run time
  Scheduler/Manual run -> Queue -> Run Orchestrator -> Tool Gateway -> six tools
                                      |                    |
                                      |                    v
                                      |              Policy Engine
                                      |                    |
                                      +----------> Approval / Delivery
                                                           |
                                                           v
                                                   Trace / Audit / Cost
```

### Logical view

- **Specification boundary:** `AgentSpec` is versioned and immutable per version; a run stores `spec_version` and cannot modify the spec.
- **Closed tool surface:** only six typed tools exist. The gateway validates arguments, enforces per-run limits, applies timeouts and rate limits, and runs network tools through an SSRF guard.
- **Single policy decision point:** autonomy level, recipient, blocked domains, PII, degraded status, and budget are evaluated by `PolicyEngine` before any outbound action.
- **Approval/delivery gate:** approvals are orchestrator-created, content-bound, single-use, and expire after 24 hours; delivery re-checks policy and uses the same gateway.
- **Evidence:** one trace ID per run connects tool calls, policy decisions, approval, delivery, diff, cost ledger, and audit events.

### Deployment view

Current local deployment (`M09-local`):

```text
Browser (localhost:8865)
   |
   v
FastAPI / Uvicorn + static frontend
   |-- SQLite data/agentforge.sqlite3
   |-- data/backups/*.sqlite3
   |-- in-process scheduler / queue
   +-- mock six-tool gateway
```

Target deployment (`M09-target`): `api` replicas, `worker` replicas, one leader `scheduler`, Redis queue/idempotency, PostgreSQL state, S3-compatible snapshots, and an egress proxy. The target is documented but not claimed as implemented.

### Technology view

| Layer | Part II target | Part III local prototype |
|---|---|---|
| UI | React + TypeScript | React 19 + TypeScript + Vite |
| API | Python + FastAPI | Python 3.12 + FastAPI + Pydantic v2 |
| Runtime | bounded orchestrator + closed gateway | implemented in-process |
| Persistence | PostgreSQL + S3 | SQLite checkpoint + append-only audit/ledger |
| Queue / scheduler | Redis + leader-elected scheduler | in-memory queue + single-process scheduler |
| Model access | provider adapter | deterministic fallback + saved DeepSeek/Qwen configuration |
| Deployment | containers + egress proxy | one machine, localhost, desktop launcher |

## 2. Key design decisions and rationale

| Decision | Rationale | Alternative rejected |
|---|---|---|
| Closed six-tool catalogue | Bounds attack surface, cost, and audit complexity | Generic HTTP/plugin/code execution |
| Versioned Spec as the runtime input | Makes each run reproducible and inspectable | Mutable prompt/workflow state |
| Single Policy Engine | One place to enforce all outbound rules | Per-tool or per-UI checks |
| Orchestrator-only approval creation | Prevents clients from manufacturing approvals | Public `POST /approvals` |
| Content fingerprint + 24h single-use approval | Prevents stale or substituted previews from being delivered | Simple approve/reject flag |
| L2 after 3 clean runs, owner only | Earns autonomy from observed behaviour | Immediate L2 or external auto-send |
| Deterministic snapshot diff | Keeps change detection independent of model judgement | Model-based diff/summary only |
| Local SQLite + backups | Reproducible course demo without infrastructure | Requiring PostgreSQL/Redis for every demo |
| Model/tool separation | Model provider can change without changing tool semantics | Treating model API as a tool API |

## 3. Change log since Part II

| Change | Motivation | Evidence |
|---|---|---|
| Implemented Spec CRUD, validation, revisions, publishing, archive and dry-run | Turn the logical Spec lifecycle into a working flow | `backend/app/api/routes/specs.py`; `backend/tests/test_specs_api.py` |
| Enforced pinned spec versions in runs | Prevent runtime drift and verify the executed version | `backend/app/services/runtime.py`; runtime tests |
| Added closed typed Tool Gateway with SSRF guard and per-run limits | Make the six-tool boundary enforceable | `backend/app/tools/gateway.py`, `ssrf.py`; gateway tests |
| Implemented approval fingerprint, expiry, single-use delivery and policy re-check | Satisfy INV-1 and prevent replay/substitution | `backend/app/services/delivery.py`; approval tests |
| Fixed approval-creation bypass; fixed L2 clean-run default; removed internal UUID from digest | Security/acceptance defects found during review | `docs/final/POC_EVALUATION.md`; commit history |
| Added deterministic scope guard and monthly schedule parsing | Close FR-06/NFR-Acc2 gap and improve schedule coverage | `backend/app/services/builder.py`; `backend/tests/test_builder_scope.py` |
| Added local role model (owner/approver/admin), health center, notifications, retry, interrupted-run recovery, backups and export | Move from a UI demo to an operable local prototype | `backend/app/services/auth.py`, `system_status.py`, `storage.py`; frontend `Login`, `SystemCenter` |
| Added model configuration for DeepSeek/Qwen and tool compatibility matrix | Separate language generation from tool execution and make unsupported combinations explicit | `backend/app/services/model_config.py`; `frontend/src/ModelConfig.tsx` |
| Rebuilt frontend in iOS-style light-only UI | Improve readability and consistency for the final demonstration | PR #6 (`feat/ios-light-ui`) |
| Re-ran scope and benchmark probes on the current code | Replace the stale 0/30 scope result and older timings | `docs/sad/evidence/scope.csv`, `samples.csv` |

## 4. Diagram index

- Context/use-case and component views: `docs/sad/models/M01.*`, `M10.*`, `M15.*`
- Local and target deployment: `docs/sad/models/M09-local.*`, `M09-target.*`
- Run/approval sequences: `docs/sad/models/M11.*`, `M12.*`, `M13.*`
- Local and target run state machines: `docs/sad/models/M14-local.*`, `M14-target.*`
- Specification state: `docs/sad/models/Spec-state.*`

## 5. Design position

The refined design is intentionally narrower than the target production architecture. It demonstrates the invariant chain — **pinned spec → policy pass → approval → delivery → trace** — on one machine, while preserving a clear migration path to PostgreSQL, Redis, independent workers, and real provider adapters.
