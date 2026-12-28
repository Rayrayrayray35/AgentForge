# AgentForge

[下载 Windows 桌面版](https://github.com/Rayrayrayray35/AgentForge/raw/refs/heads/build/windows-news/windows/AgentForge.exe) · [文件校验值](https://github.com/Rayrayrayray35/AgentForge/blob/build/windows-news/windows/AgentForge.exe.sha256) · [使用指南](docs/ui/README.md)

桌面版支持托盘常驻、服务恢复、模型连接测试和可取消的运行进度。在简报编辑页可切换普通与专业模式，设置新草稿偏好，并核对自然语言识别出的配置。


**A Natural-Language Studio for Recurring Briefing Agents**

SAD（System Analysis and Design）课程项目。用户用自然语言描述一个周期性的信息简报需求，AgentForge 生成一份可检查、可验证、可版本化的 Agent Specification，并在**封闭的六工具目录**与**人工审批门**下运行。

> **[新版工作台](docs/ui/README.md)** 提供角色首页、四步创建、自动暂存、排程预览、通知与搜索。桌面版默认需要登录。模型设置支持实际外部调用，演示时请留空密钥。

> **本机原型 0.2.0** 已集成运行分支与前端，提供 SQLite 存储、可开关定时、隔离试跑、审批与预算控制；模型设置页可保存 DeepSeek / 通义千问的模型、版本与 API 配置，并展示六工具与模型 API 的兼容性声明。系统中心提供本地角色登录、健康监控、通知、异常重试与备份恢复。可在离线模拟和联网新闻之间切换，支持真实搜索、订阅源采集与 AI 摘要。投递为模拟。[联网简报指南](docs/ui/README.md#联网新闻简报) · [启动与复测](docs/ui/README.md) · [接口](docs/api-contract.md) · [逐项验收](docs/SAD-review.md)。下方分工与目标架构保留课程基线。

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
| Backend / Spec & Builder | 杨哲骐 | [#1](https://github.com/Rayrayrayray35/AgentForge/issues/1) | 已有版本 API、校验、模板与适配器协议。已接入模型客户端，待接入 PostgreSQL |
| Runtime / Tools & Policy | 宋金昊 | [#2](https://github.com/Rayrayrayray35/AgentForge/issues/2) | 运行分支已集成，桌面版单进程调度与模拟投递通过测试 |
| Frontend / UX | 丁子峻 | [#3](https://github.com/Rayrayrayray35/AgentForge/issues/3) | 本地三页、版本对比、试运行、审批与账本已联调 |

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
- **Part III 最终材料（Assignment 3）**：`docs/final/README.md`
  - Summary、Refined Design、Prototype/PoC、PoC Evaluation、Production Progress、Agentic Development、Open Issues/Risks、AI Tools Reflection、Contributions
