# Progress toward the Production System

## 1. Completed in the Part III prototype

| Area | Completed | Current limitation |
|---|---|---|
| Design-time Spec | Versioned Spec, validate, revise, publish, archive, estimate, dry-run | In-memory/SQLite single-process store; no PostgreSQL migrations |
| Builder / scope | Deterministic draft fallback, schedule parsing (daily/weekly/monthly/Beijing time), out-of-scope refusal | No real LLM provider call; no multi-turn clarification |
| Tool runtime | Closed six-tool gateway, argument validation, limits, timeout, rate limit, SSRF guard | Tools are deterministic mocks; no real providers |
| Orchestration | Bounded loop (≤8 steps, ≤6 calls, ≤2 retries, 180 s), budget checks, deterministic diff | Single-process in-memory queue; no distributed worker |
| Policy / approval | Single Policy Engine, PII detection, content fingerprint, 24h single-use approval, L2 clean-run rule | Local demo roles, no production identity; PII rules are heuristic |
| Delivery | Simulated `send_digest`, retry and `delivery_failed` states | No real email/chat provider or provider receipt |
| Observability | Trace ID, audit events, cost ledger, system overview, notifications | No external metrics/tracing backend or long-term retention job |
| Operations | Manual/startup/24h backup, restore, JSON export, health checks, retry, interrupted-run recovery | Single-machine only; backup schedule runs only while app is alive |
| Frontend | Studio, Runs, Approvals, Model settings, System Center, login/role UI | No real user registration, no accessibility audit, desktop target only |

## 2. Remaining design and build work

### Phase A — Real data and model path

1. OpenAI-compatible provider call path for DeepSeek/Qwen is implemented with deterministic fallback; live-key integration/quality validation remains.
2. Add token accounting to the cost ledger; reconcile estimates with actual usage.
3. Replace mock `search_web`, `fetch_page`, `read_feed`, `parse_document` with real adapters behind the existing gateway.
4. Add source reachability, robots.txt/policy checks and citation-to-source mapping.
5. Add real `send_digest` provider (email or webhook) with receipt confirmation.

### Phase B — Production architecture

1. Move Specs, runs, approvals, traces and audit to PostgreSQL.
2. Move queue and idempotency keys to Redis; run the scheduler as a single leader.
3. Run workers as independent processes with at-least-once queue semantics and idempotent run handling.
4. Move snapshots/documents to S3-compatible storage.
5. Put all outbound network calls behind an egress proxy and keep HTTPS/SSRF policy.

### Phase C — Security and operations

1. Replace demo accounts with real authentication, MFA for admins, and tenant isolation.
2. Add secrets management; remove plaintext API keys from local checkpoint storage.
3. Implement retention/deletion jobs and export policies.
4. Add structured metrics, alerting, and an emergency stop that blocks all execution and delivery.
5. Add backup restoration drills and a disaster-recovery runbook.

### Phase D — Evaluation and delivery

1. Run the 8-person usability study, SUS survey and task timing.
2. Expand the adversarial scope set with unseen prompts.
3. Build the 60-page citation/fact-labeling evaluation and 30 repeated fault-injection tests.
4. Add real browser compatibility checks and production load tests.

## 3. Practical plan

| Milestone | Goal | Exit criterion |
|---|---|---|
| M1 | Real provider + token accounting | A published spec can be drafted/summarised through DeepSeek or Qwen, with actual cost in ledger |
| M2 | Real source tools + citations | A briefing can trace every claim to a fetched source and pass policy |
| M3 | Real delivery + receipt | Approved digest reaches a real inbox/webhook and records a receipt |
| M4 | Production storage/queue | API/worker/scheduler can restart independently without losing or duplicating runs |
| M5 | Security/operations | Real roles, secrets, retention, metrics and emergency stop verified |
| M6 | Final evaluation | UAT, golden set, adversarial set and reliability report accepted |

## 4. Current position

The project is at the end of **local prototype / PoC** and the beginning of **production adapter work**. The bounded architecture, policy/approval chain, evidence model and local UX are in place; the next risk is not UI capability but real-provider correctness, security, and operational reliability.
