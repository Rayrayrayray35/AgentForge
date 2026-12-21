# AgentForge

**A Natural-Language Studio for Recurring Briefing Agents**

SAD（System Analysis and Design）课程项目。用户用自然语言描述一个周期性的信息简报需求，AgentForge 生成一份可检查、可验证、可版本化的 Agent Specification，并在**封闭的六工具目录**与**人工审批门**下运行。

> 当前仓库是 **项目框架 / 设计基线落地版**：目录、接口骨架、领域模型、团队分工和 ADR 已就位；具体实现按 `docs/team-plan.md` 与 Issues 推进。

## Team

| 成员 | 学号 | 主要职责 |
|---|---:|---|
| 杨哲骐 | 2450318 | Backend / Spec & Builder：FastAPI、Pydantic Spec、Spec CRUD/版本、Builder/Validator、PostgreSQL 模型、接口契约 |
| 丁子峻 | 2454357 | Frontend / UX：React + TypeScript SPA、Spec Studio、Approval 队列、Run 历史与 Diff/成本视图 |
| 宋金昊 | 2352164 | Runtime / Tools & Policy：Scheduler、Redis 队列、Run Orchestrator、六工具 Gateway、Policy Engine、Approval/Delivery、Audit/Cost/Trace |

详细分工见 [`docs/team-plan.md`](docs/team-plan.md)。

### Workstreams & ownership

| Workstream | Owner | Issue | 当前状态 |
|---|---|---|---|
| Backend / Spec & Builder | 杨哲骐 | [#1](https://github.com/Rayrayrayray35/AgentForge/issues/1) | 首版已落地：draft/validate/version/publish API，6 个测试通过；下一步接 PostgreSQL 与 provider adapter |
| Runtime / Tools & Policy | 宋金昊 | [#2](https://github.com/Rayrayrayray35/AgentForge/issues/2) | 框架与接口占位；待实现 Scheduler、Orchestrator、Gateway、Policy、Approval/Delivery |
| Frontend / UX | 丁子峻 | [#3](https://github.com/Rayrayrayray35/AgentForge/issues/3) | 框架与页面占位；待实现 Spec Studio、Runs、Approvals 与 Trace/Cost 视图 |

分工原则：每个人对自己的 workstream 端到端负责；跨边界字段/状态变更先在本 Issue 或 ADR 对齐，再改代码。共享责任包括接口契约、端到端 demo、CI 和最终文档。

## Architecture in one minute

- **Design time**: `Studio API` → `Builder Agent` → `Spec Validator` → 版本化、不可变的 Agent Spec。
- **Run time**: `Scheduler` → Redis queue → `Run Orchestrator`（≤8 steps、≤6 tool calls、≤2 retries、180s）→ `Tool Gateway` → `Policy Engine` → `Approval/Delivery`。
- **Guardrail**: 任何出站动作必须同时具备 **pinned spec version + passing policy check + explicit human approval**（L2 对 owner 的场景除外）。
- **Six typed tools**: `search_web`, `fetch_page`, `read_feed`, `parse_document`, `diff_snapshot`, `send_digest`。
- **Stack**: React + TypeScript, Python 3.12 + FastAPI + Pydantic, PostgreSQL, Redis, S3-compatible object store.

详见 [`docs/architecture.md`](docs/architecture.md) 与 [`docs/design-baseline.md`](docs/design-baseline.md)。

## Repository map

```text
AgentForge/
├─ backend/                 FastAPI / Python 3.12 skeleton
│  ├─ app/
│  │  ├─ api/routes/        specs, runs, approvals, health
│  │  ├─ core/              settings
│  │  ├─ models/            Pydantic schemas / enums
│  │  ├─ services/          builder, validator, scheduler, orchestrator, policy, audit
│  │  └─ tools/             six-tool catalogue + gateway stub
│  ├─ tests/
│  └─ pyproject.toml
├─ frontend/                React + TypeScript + Vite skeleton
│  └─ src/
│     ├─ pages/             SpecStudio, Runs, Approvals
│     ├─ components/
│     └─ api/
├─ infra/                   docker-compose: PostgreSQL + Redis + MinIO
├─ docs/
│  ├─ architecture.md
│  ├─ team-plan.md
│  ├─ design-baseline.md
│  ├─ adr/
│  └─ reference/            original SDD Part II document
└─ .github/workflows/ci.yml
```

## Quickstart

### Backend

```bash
cd backend
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000/docs>.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

### Infrastructure

```bash
cd infra
docker compose up -d
```

## Working agreement

- `main` 不直接 push；每个任务从 `feat/<area>-<slug>` 切出，PR 至少 1 个 review。
- 接口/字段/状态变更先改 `docs/architecture.md` 或 ADR，再改代码。
- 每个 PR 写清：关联 Issue、改动、验证方式、影响面、回退方式。
- 设计不变量优先于实现便利：**没有 pinned spec + policy pass + approval，不允许出站**。

## Reference

- 原始 SDD Part II：`docs/reference/AgentForge_SDD_PartII.docx`
- 设计摘要：`docs/design-baseline.md`
- 架构与组件：`docs/architecture.md`
- 分工与里程碑：`docs/team-plan.md`
