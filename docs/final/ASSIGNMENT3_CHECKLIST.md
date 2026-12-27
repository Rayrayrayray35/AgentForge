# Assignment 3 Requirement Check

Source: `System Analysis & Design Assignment_3.pdf` (Part III, 30%, due 2027-01-01 19:00).

## 1. Artifact coverage

| # | Assignment requirement | Coverage | Status |
|---:|---|---|---|
| 1 | Summary (~500 words) | [SUMMARY.md](SUMMARY.md) | Ready (445 words) |
| 2 | Refined Design: logical/deployment/technology views, diagrams, decisions and change log | [REFINED_DESIGN.md](REFINED_DESIGN.md); `docs/sad/models/`; `docs/architecture.md`; `docs/adr/` | Ready, with explicit target/local distinction |
| 3 | Prototype and PoC: code link, run instructions, demo address/account, coverage/limitations | [PROTOTYPE.md](PROTOTYPE.md); README Quickstart | Ready; local URL `http://127.0.0.1:8865`; demo accounts documented |
| 4 | PoC Evaluation: questions, method, results, implications | [POC_EVALUATION.md](POC_EVALUATION.md); `docs/sad/evidence/` | Updated with current 151 tests and 230-probe scope result |
| 5 | Progress toward Production System | [PRODUCTION_PROGRESS.md](PRODUCTION_PROGRESS.md) | Ready; phased plan and gaps |
| 6 | Agentic Development Reflection | [AGENTIC_DEVELOPMENT.md](AGENTIC_DEVELOPMENT.md) | Ready; includes review/verification examples |
| 7 | Open Issues and Risks | [OPEN_ISSUES_RISKS.md](OPEN_ISSUES_RISKS.md) | Ready; includes risk matrix and release gates |
| 8 | AI Tools Reflection | [AI_TOOLS_REFLECTION.md](AI_TOOLS_REFLECTION.md) | Ready; strengths, limitations, quality assessment |
| 9 | Team member contributions | [CONTRIBUTIONS.md](CONTRIBUTIONS.md) | Ready |

## 2. Gaps fixed during this check

1. **Stale scope evidence:** the old `docs/sad` package reported 0/30 out-of-scope rejection. The guard missed `整理桌面文件`, `把文档翻译成日文`, and `Print this PDF`. Three hard-negative rules were added, and `docs/sad/scope_check.py` now reports **230 probes / 0 unexpected drafts**.
2. **Stale benchmark evidence:** `docs/sad/benchmark.py` failed because the scope guard rejected `"Daily news topic N"`. `news` was added as a positive briefing signal; the 50-run benchmark now passes and `samples.csv` is refreshed.
3. **Missing final-artifact mapping:** `docs/final/` now maps all nine Assignment 3 artifacts to concrete files.
4. **Documentation drift:** `docs/sad/README.md`, `RTM.md`, `TEST.md`, `NFR.md` are marked as the 2026-12-23 historical baseline; current evidence is linked to `docs/final/`.
5. **UI instructions drift:** `docs/ui/README.md` now notes the current `8865` deployment, login accounts, Model settings and System Center, while preserving the original frontend demo notes.

## 3. Remaining submission work

- Produce the final presentation slides and a recorded demo fallback (assignment Section 2/4).
- Include the final Canvas submission package before **2027-01-01 19:00**.
- If time permits, run the 8-person UAT/SUS study, add unseen adversarial prompts, and update `docs/final/POC_EVALUATION.md` with those results.

## 4. Current evidence snapshot

- Backend tests: **151 passed**.
- Scope probe: **230 probes, 0 unexpected drafts**.
- Benchmark: **50/50 exact simulated cost match** at $0.025; no sample above $0.15.
- Frontend: `npm run build` passed.
- Local deployment: `http://127.0.0.1:8865` (SQLite + role login + system center + model settings).
