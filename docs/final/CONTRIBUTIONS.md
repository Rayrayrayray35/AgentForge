# Team Member Contributions

## 1. Contribution summary

| Member | Role | Design | Development | Evaluation | Integration / delivery |
|---|---|---|---|---|---|
| 杨哲骐 (2450318, Rayrayrayray35) | Tech Lead / Backend & Spec | Spec/API contract, design-time/run-time boundary, model/tool compatibility statement | FastAPI routes, Spec Builder/Validator, scope guard, model configuration, roles/auth, health center, notifications, retry/recovery, backups/export | Scope probes, regression tests, POC evaluation, technical documentation | PR review, branch integration, conflict resolution, desktop deployment, final artifact preparation |
| 丁子峻 (2454357, Stein1120) | Frontend & UX | Studio/Runs/Approvals UX, local-prototype interaction flow, version diff and dry-run experience | React/TypeScript Studio, Runs, Approvals; local SQLite checkpoint, budget/workspace API; frontend smoke script | Browser smoke checks, UI/contract alignment, acceptance review | Frontend branch PR/integration, UI evidence and screenshots |
| 宋金昊 (2352164, codeditorSong) | Runtime & Guardrails | Scheduler/Orchestrator/Gateway/Policy/Approval design, bounded loop and delivery rules | Runtime services, six-tool gateway, SSRF guard, approval/delivery, audit/cost/trace, worker/scheduler tests | Runtime and guardrail tests, benchmark evidence, later iOS-style frontend UI integration (PR #6) | Runtime PR, lint/cleanup, iOS light UI integration, branch coordination |

## 2. Shared responsibilities

- All members reviewed the system boundary, MQTT/HTTP-free local tool policy, Spec fields, approval behavior and demo flow.
- All members contributed to branch review and issue/PR coordination.
- All members reviewed AI-assisted output before acceptance and checked that tests, docs and demo behavior matched.
- Each member can explain the overall flow: design-time Spec → validation → pinned run → bounded tool calls → policy → approval → delivery → trace.

## 3. Traceability

- Backend/Spec work is visible in `backend/app/api/routes/`, `backend/app/services/`, and `backend/tests/`.
- Frontend/UX work is visible in `frontend/src/`, `frontend/smoke.mjs`, and `docs/ui/`.
- Runtime work is visible in `backend/app/services/{scheduler,orchestrator,delivery,worker,policy,audit}.py`, `backend/app/tools/`, and `docs/sad/`.
- Integration history is visible in PRs #4, #5 and #6 and the `main` branch commit history.

> Exact commit-level attribution can be inspected with `git log --stat` on the repository; this document records ownership by workstream and final responsibility.
