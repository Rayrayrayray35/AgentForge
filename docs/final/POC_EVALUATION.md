# PoC Evaluation

## 1. Questions and assumptions tested

The Part III prototype evaluated the following design questions:

1. **Can a narrow, versioned spec plus a closed tool surface make a briefing agent inspectable?**
2. **Can the runtime enforce the approval gate and single-use delivery even under replay or restart?**
3. **Can the scope guard reject out-of-family requests while still accepting valid recurring-briefing prompts?**
4. **Can a bounded loop and a simulated cost model keep each run within the stated budget?**
5. **Can the design survive a process restart without losing pending approvals, audit events or cost entries?**
6. **Can the local stack (React + FastAPI + SQLite + one process) demonstrate the full flow without external infrastructure?**

## 2. Method and evidence

| Question | Method | Result | Implication |
|---|---|---|---|
| Inspectable, versioned execution | API tests for Spec revisions/publishing and pinned versions; run/trace tests | 151 backend tests pass; a run records its `spec_version` and tool calls | Spec version pinning is enforceable in the prototype |
| Approval and outbound safety | Orchestrator, delivery and API tests: unapproved send, approve/reject, expiry, duplicate approve, archive cancellation, content binding | No send before approval in tested paths; repeat approve returns 409; expired/rejected approvals cannot deliver | Keep Policy Engine and approval binding as core invariants; add real timing/fault injection later |
| Scope guard | `docs/sad/scope_check.py`: 200 valid briefing prompts + 30 out-of-scope prompts | 230 probes, **0 unexpected drafts**; all 30 out-of-scope prompts returned failure responses | FR-06/NFR-Acc2 is now satisfied on the probe set; add unseen adversarial prompts before release |
| Budget and bounded loop | Orchestrator tests; 50-run benchmark in `docs/sad/benchmark.py` | 50/50 simulated costs exactly $0.025; no sample above $0.15; test suite covers step/call/deadline limits | The cost/loop boundary works for the mock load; real model/tool cost remains unmeasured |
| Restart and persistence | Desktop API tests with SQLite checkpoints; backup/restore tests | Pending approval survives restart; approve-once behavior remains; backup/restore returns to saved state | SQLite is sufficient for a single-process demo; production needs transactional multi-instance storage |
| Local stack feasibility | Local desktop launch, frontend build, health/API checks, browser smoke evidence | App serves frontend and API on `127.0.0.1:8865`; 151 backend tests pass | Thin local stack is viable for course demonstration and review |

### Benchmark sample (50 sequential runs, simulated tools)

| Measurement | Mean | P95 | P99 |
|---|---:|---:|---:|
| Draft generation | 23.342 ms | 30.388 ms | 68.856 ms |
| Manual run to awaiting approval | 28.974 ms | 43.237 ms | 91.041 ms |
| Approval list + trace read | 12.784 ms | 21.189 ms | 75.910 ms |
| Approve and return | 26.084 ms | 35.868 ms | 42.476 ms |

All 50 simulated estimates and ledger totals were $0.025. These numbers measure local Python/test-client work only; they exclude browser rendering, real network I/O, model token time, and human approval latency.

## 3. What the PoCs support

- The **trust boundary** is enforceable on the implemented paths: closed tools, version pinning, policy decision, approval binding, single-use delivery and trace evidence work together.
- The **scope boundary** is now a real product behaviour, not only documentation: non-briefing prompts receive a clear refusal and no draft.
- The **local prototype** is repeatable: a single machine can serve the UI/API, persist state and reproduce a complete demonstration.
- **Cost control** is credible for the mock tool catalogue: exact ledger reconciliation and a hard per-run cap.

## 4. What the PoCs do not establish

- The OpenAI-compatible model call path is implemented and unit-tested with a fake opener, but no live DeepSeek/Qwen call with a real key was evaluated; token latency, quality and provider cost are unknown.
- The six tools are deterministic mocks; live search, page retrieval, RSS parsing, document extraction and email delivery were not tested.
- No 8-person usability study or SUS measurement has been completed.
- Multi-tenant isolation, high availability, real retention/deletion policies and adversarial production traffic are not covered.
- The benchmark is not a production load test.

## 5. Decision

Proceed with the narrow briefing-agent design as a **local, auditable prototype**. Before claiming production readiness, the next evaluation must cover real provider/tool adapters, unseen out-of-scope prompts, fault injection, multi-user isolation, and controlled user testing.
