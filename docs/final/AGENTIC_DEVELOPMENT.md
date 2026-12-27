# Agentic Development Reflection

## 1. How AI coding / agentic development was used

The team used AI coding assistants as an accelerator for four activities:

1. **Scaffolding**: generating initial FastAPI/Pydantic routes, service boundaries, React components, CSS systems and test skeletons.
2. **Implementation support**: drafting repetitive code such as schema validation, tool argument validators, state enums, UI forms and documentation tables.
3. **Review and verification**: using an agentic assistant to inspect branches, run tests, compare code against the SDD and locate mismatch between docs, UI and backend.
4. **Documentation**: producing architecture summaries, API tables, positioning documents and presentation notes from the actual repository structure.

The team did not treat AI output as authoritative. The human owner of each workstream reviewed behaviour, ran tests, checked interface contracts and decided what was accepted.

## 2. Verification approach

The main verification loop was:

1. Write or update the Spec/API contract.
2. Implement the smallest change.
3. Run backend tests (`pytest`), frontend type-check/build, and targeted scripts.
4. Review the diff for boundary violations: approval creation, L2 auto-delivery, model/tool confusion, PII leakage, missing persistence.
5. Add a regression test for every defect found.
6. Update README / API contract / evaluation evidence when behaviour changed.

Examples of AI-assisted code that required correction after review:

- A public `POST /api/approvals` route allowed an arbitrary client to create an approval outside the orchestrator; it was removed.
- L2 auto-delivery initially treated missing clean-run history as sufficient; the rule was changed to default `prior_clean_runs=0` and count clean runs in the worker.
- An internal UUID in the digest triggered the phone-number PII regex; the internal ID was removed from digest text and a fixed-ID regression test was added.
- The initial Builder accepted out-of-scope prompts and returned a plausible briefing template; a scope guard and 30+ negative cases were added.
- The `docs/sad` acceptance package was written at commit `531d457` and became stale after role/system-center/scope work. The review process now checks the document baseline against the code baseline before submission.

## 3. Development iterations and outcomes

- **Iteration 1 — skeleton:** design-time Spec, six-tool catalogue, basic frontend and runtime skeleton. Outcome: end-to-end shape visible, but many stubs.
- **Iteration 2 — runtime branch:** scheduler, bounded orchestrator, gateway/SSRF, policy, approval/delivery, audit/cost/trace. Outcome: real runtime semantics and 88 tests.
- **Iteration 3 — local prototype:** SQLite checkpoint, local scheduler toggle, version diffs, dry-run, approval binding, 93→134 tests. Outcome: repeatable single-machine demo.
- **Iteration 4 — review fixes:** approval bypass closed, L2 clean-run gate enforced, UUID PII removed, scope guard added. Outcome: critical acceptance defects fixed with regression tests.
- **Iteration 5 — operations and UI:** roles/login, system health/notifications/retry/backups, model configuration/compatibility matrix, iOS-style light UI. Outcome: current 147-test prototype.

## 4. What worked

- Using **tests as the contract** made AI-generated changes easier to verify than reviewing prose.
- Keeping one owner per workstream prevented parallel edits from silently changing another owner's boundary.
- Asking the assistant to compare implementation against the SDD and against the UI preview often found mismatches that happy-path tests missed.
- Small, focused commits with explicit issue/PR descriptions made it possible to trace which change introduced a bug.

## 5. What did not work well

- AI-generated code can look complete while missing a boundary: the approval bypass and L2 default are examples.
- Generated acceptance documents can describe an older commit and become misleading; baseline hashes and dates must be checked.
- UI code can pass TypeScript compilation but still need manual browser verification; build success is not UX acceptance.
- Long generated files are harder to review than many small, tested modules; the team had to rely on targeted tests and diff review.
- Agentic development still needs human decisions about scope, risk and product boundaries; it does not replace design judgement.

## 6. Harness design experience

The most useful harness was not a complex agent framework but a set of simple controls:

- a pinned commit baseline;
- a small test suite per service boundary;
- explicit invariants (INV-1, closed tools, bounded loop);
- reproducible scripts for scope and performance probes;
- a repeatable local launch command;
- a review checklist focused on approvals, budgets, PII, persistence and version pinning.

This harness made AI assistance productive without letting generated code silently expand the product boundary.
