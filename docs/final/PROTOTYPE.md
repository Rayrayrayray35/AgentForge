# Prototype and PoC

## 1. Repository and local deployment

- Repository: `https://github.com/Rayrayrayray35/AgentForge`
- Branch: `main`
- Local deployment folder: `C:\Users\Ray\Desktop\AgentForge`
- Local URL: `http://127.0.0.1:8865`
- Startup: double-click `启动AgentForge.cmd`

The desktop launcher starts the latest workspace project (`C:\Users\Ray\.openclaw\workspace\AgentForge`) using the Python environment in `backend\.venv`, serves `frontend\dist`, and persists data in `data\agentforge.sqlite3`.

## 2. Demo accounts

| Role | Username | Password | Main permissions |
|---|---|---|---|
| Owner | `owner` | `owner123` | View, create/validate/publish specs, run, retry |
| Approver | `approver` | `approver123` | View, approve/reject approvals |
| Admin | `admin` | `admin123` | All permissions, model config, backups, restore, schedule |

These are local demonstration accounts, not a production identity system.

## 3. Implemented scope

- Natural-language draft generation with deterministic fallback and scoped rejection.
- Spec create/list/get/validate/revisions/versions/publish/archive/dry-run.
- Closed six-tool gateway with argument validation, per-run limits, rate limiting, timeouts, SSRF checks and deterministic snapshot diff.
- Bounded run orchestration: ≤8 steps, ≤6 tool calls, ≤2 retries, 180 s, $0.15 per-run cap.
- Policy Engine: autonomy levels, recipients, blocked domains, PII, budget, degraded runs.
- Approval/delivery: content fingerprint, version/run/recipient binding, 24-hour expiry, single use, delivery retries.
- L2 owner-only auto-delivery only after 3 clean runs of the same version.
- Trace, audit events, cost ledger and page-level cost/budget display.
- Local role login, system health, notifications, retry, interrupted-run recovery, manual/auto backups, restore, JSON export.
- Model configuration for DeepSeek and Qwen; API key masking; explicit six-tool / model-API compatibility matrix.
- OpenAI-compatible model client for DeepSeek/Qwen: Builder draft generation and digest synthesis use the saved configuration when an API key is present, with deterministic/template fallback on failure.
- Editorial operations-desk visual refresh: dark index rail navigation, split login cover, serif display headings, mineral/cobalt/butter palette, and responsive top navigation on narrow screens (`frontend/src/theme.css`).
- Desktop deployment with SQLite persistence and built frontend assets.

## 4. What is intentionally left out

- Real external tool endpoints (search/fetch/RSS/document parsing) are still deterministic mocks.
- Real-provider output quality, latency and token cost have not been evaluated without an API key.
- Real search/fetch/RSS/document parsing services (tools are deterministic mock implementations).
- Real email/delivery provider and provider receipts.
- Production authentication, multi-tenant isolation, MFA and secrets management.
- PostgreSQL, Redis, independent worker processes, S3 and egress proxy.
- Real content-quality scoring, citation grounding on live pages, and the full UAT/golden-set evaluation.

## 5. Run instructions for development

From the repository root:

```powershell
cd backend
uv sync --no-dev
cd ..\frontend
npm install
npm run build
cd ..
$env:PYTHONPATH = (Resolve-Path backend).Path
backend\.venv\Scripts\python frontend\desktop\launcher.py --db "$PWD\data\agentforge.sqlite3" --port 8865
```

For the local prototype, the desktop `启动AgentForge.cmd` also sets `AGENTFORGE_REQUIRE_AUTH=1`.

## 6. Evidence

- Backend: `151 passed` in the final local test run.
- Frontend: `npm run build` passed.
- Scope probe: 230 probes, **0 unexpected drafts**.
- Benchmark: 50/50 simulated cost matches at $0.025; details in `docs/sad/evidence/samples.csv`.
- Browser smoke script: `frontend/smoke.mjs` (requires local Chrome and a disposable port/database).
