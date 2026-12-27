# Open Issues and Risks

## 1. Open issues

| ID | Issue | Impact | Current status / next action |
|---|---|---|---|
| OI-1 | Live DeepSeek/Qwen calls have not been validated with a real API key | Model quality, latency and token cost remain unverified | OpenAI-compatible call path is implemented; add a real-key integration test and token cost ledger |
| OI-2 | Six tools are deterministic mocks | Real search, fetch, RSS, document parsing and delivery are unverified | Add live adapters behind the existing gateway and policy |
| OI-3 | `send_digest` is simulated | No real receipt or mailbox confirmation | Add SMTP or email API provider with receipt record |
| OI-4 | No production identity / multi-tenant isolation | Demo accounts cannot protect real data | Add real auth, MFA for admin, tenant boundaries |
| OI-5 | SQLite checkpoint and in-memory queue are single-process | No multi-instance availability or crash-safe queue | Migrate to PostgreSQL + Redis + independent workers |
| OI-6 | Backups run only while the app is alive | A closed app may miss the 24h auto backup | Move backup to OS scheduler/service and test restore |
| OI-7 | Citation/fact grounding is not evaluated on live sources | Digest claims cannot be fully verified | Build 60-page labeling set and citation mapping |
| OI-8 | No completed 8-person UAT / SUS study | Usability target not yet measured | Run UAT kit in `docs/sad/uat/` and record results |
| OI-9 | Scope guard is heuristic | Unseen adversarial prompts may pass | Add unseen adversarial set, track false negatives/positives |
| OI-10 | There is no emergency stop for all runs/delivery | Operator cannot immediately halt all outbound work | Add global kill switch and test within one minute |
| OI-11 | Local API key is stored in local SQLite checkpoint | Local disk compromise could expose credentials | Use OS keyring/secret store; encrypt if persistence needed |
| OI-12 | Model configuration is wired to Builder/digest but token cost is not yet converted to USD | Cost view covers simulated tool cost only | Add provider pricing/token ledger once billing rules are confirmed |

## 2. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Model API key leaks on a shared demo machine | Medium | High | Use non-production keys, OS keyring/secret store, avoid shared accounts |
| Real source tools introduce SSRF or content injection | Medium | High | Keep gateway allowlist, HTTPS-only SSRF checks, content size caps, egress proxy |
| Real delivery sends a bad digest | Medium | High | Approval content binding, policy re-check, start with owner-only delivery, test provider receipts |
| Scope guard rejects a valid briefing | Medium | Medium | Keep a golden set of valid prompts; add regression cases when false positives appear |
| Unseen out-of-scope request creates a fake draft | Medium | Medium | Expand adversarial set; require 100% refusal on release checks |
| SQLite corruption / concurrent access | Low–Medium | High | Single-process restriction, backup/restore tests; migrate to PostgreSQL for production |
| Stale documentation misrepresents the current build | Medium | Medium | Pin document baseline to commit; review docs in each PR |
| AI-generated code introduces boundary bugs | Medium | High | Human review, regression tests for approval/L2/PII/scope, mandatory PR review |
| Overclaiming production readiness in presentation | Medium | Medium | Use `docs/final/PRODUCTION_PROGRESS.md` and clearly separate local prototype from target |

## 3. Release gates before claiming production readiness

1. Zero unapproved outbound sends and zero duplicate deliveries under fault injection.
2. Real provider cost tracked in ledger; monthly cap enforced per account.
3. Real source citations verified against fetched content.
4. Real auth, tenant isolation, secret storage and audit retention verified.
5. UAT, SUS and browser compatibility results collected.
6. Backup restore and emergency stop drills pass.
