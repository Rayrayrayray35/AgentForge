# 团队分工与实施计划

## 1. 成员与主责

| 成员 | 学号 | 角色 | 主责模块 | 不碰/需 review |
|---|---:|---|---|---|
| 杨哲骐 | 2450318 | Tech Lead / Backend-Spec | `backend/app/api/**`、`backend/app/models/**`、`backend/app/core/**`、`backend/app/services/builder.py`、`backend/app/services/validator.py`、Spec 版本与接口契约 | Runtime/Policy/Tools 的实现细节需宋金昊 review；前端实现不直接改 |
| 丁子峻 | 2454357 | Frontend & UX | `frontend/**`、`docs/ui/**`、Approval/Studio/Run 页面、状态徽标、Diff 视图、前端 API client | 不改后端业务实现；接口字段变更需杨哲骐确认 |
| 宋金昊 | 2352164 | Runtime & Guardrails | `backend/app/services/scheduler.py`、`orchestrator.py`、`policy.py`、`audit.py`、`backend/app/tools/**`、Redis/Scheduler/Delivery 相关实现 | Spec/Builder/Validator 的实现需杨哲骐 review；前端不改 |

> 代码所有权不是“禁止阅读”：所有人都可以读全仓库、提 Issue、留 review；修改跨边界代码前先在该 Issue/PR 里 @ owner 确认。

## 2. 三条工作流

### 2.1 Spec & Studio（杨哲骐）

- Agent Spec 的 Pydantic schema、版本号、不可变版本规则；
- `POST/GET /api/specs`、校验、发布/归档；
- Builder Agent 的 LLM adapter 接口与模板 fallback；
- Spec Validator：schema、六工具成员检查、策略字段、成本估算；
- PostgreSQL 持久化与迁移（与 A 的 infra 约定对齐）；
- 对外 API 契约与 `docs/api-contract.md`。

**第一个可交付**：`POST /api/specs` 能给出一份通过 schema 校验的 spec，`POST /api/specs/{id}/validate` 能返回 field-level errors。

### 2.2 Runtime & Guardrails（宋金昊）

- Scheduler：按 `scheduled_at` 生成幂等 key，Redis 队列投递；
- Run Orchestrator：固定 8 步以内、6 次工具调用以内、2 次重试以内、180 秒预算；
- Tool Gateway：六工具 allowlist、参数校验、超时/限流、SSRF guard；
- Policy Engine：autonomy level、recipient、blocked domains、PII、budget；
- Approval/Delivery：单次使用、24h 过期、exactly-once 语义；
- Audit/Cost/Trace：每次 run 一个 trace id，append-only 事件。

**第一个可交付**：`POST /api/runs` 能把一个已发布 spec 投递到队列，worker 能跑出一个 `awaiting_approval` 的 run。

### 2.3 Frontend & UX（丁子峻）

- React + TypeScript + Vite 工程；
- `Spec Studio`：自然语言输入、结构化 Spec 表单、工具目录、校验错误；
- `Runs`：运行历史、状态时间线、trace/cost 概览；
- `Approvals`：待审批预览、diff、批准/拒绝、过期/失效状态；
- 统一 `StateBadge`、空态、错误态、加载态；
- 页面与 API 的字段映射，保持与 `docs/architecture.md` 的契约一致。

**第一个可交付**：Approval 页面能列出待审批 run，显示 preview 与 diff，并调用 approve/reject。

## 3. 共享责任

| 事项 | 负责人 | 说明 |
|---|---|---|
| 架构与 ADR | 杨哲骐 | 任何接口/状态/工具变更先改文档 |
| Runtime 设计评审 | 宋金昊 | 重点看 bounded loop、幂等、SSRF、policy |
| Frontend 设计评审 | 丁子峻 | 重点看 approval 可理解性、错误态、空态 |
| CI / 环境 | 杨哲骐 | 后端 lint/test + 前端 build；infra compose |
| 集成测试 | 三人共同 | 至少一条 `spec → run → approval → delivery` 端到端路径 |
| 文档与答辩 | 三人共同 | 杨哲骐汇总，丁子峻做 UI 截图，宋金昊补运行时/Guardrail 章节 |

## 4. 里程碑

| 里程碑 | 目标 | 主要产出 | 负责人 |
|---|---|---|---|
| M0 | 仓库框架 | README、架构、分工、ADR、CI、backend/frontend skeleton | 杨哲骐 |
| M1 | Spec 可用 | Spec schema、CRUD、验证错误、Builder fallback | 杨哲骐 |
| M2 | 单次运行可用 | Scheduler 入队、Orchestrator 骨架、六工具 stub | 宋金昊 |
| M3 | 审批闭环 | Approval/Policy/Audit、approve/reject、trace | 宋金昊 + 杨哲骐 |
| M4 | 前端主流程 | Spec Studio、Runs、Approvals 三页可走通 | 丁子峻 |
| M5 | 端到端演示 | NL → spec → run → approval → digest | 三人共同 |
| M6 | 评估与收尾 | 黄金集 smoke、错误态、README/答辩材料 | 三人共同 |

## 5. 分支与 PR 约定

- `main` 为稳定基线，不直接 push；
- 任务分支：`feat/backend-spec-xxx`、`feat/runtime-xxx`、`feat/frontend-xxx`、`docs/xxx`；
- PR 至少 1 个 review；跨模块改动要 @ 对应 owner；
- PR 描述包含：关联 Issue、改动、验证方式（命令/接口/页面路径）、影响面、回退方式；
- 合并前：后端 `pytest`/lint 通过，前端 `npm run build` 通过。

## 6. 完成定义（DoD）

- 代码或文档改动与 Issue 对齐；
- 接口/状态/字段与 `docs/architecture.md` 一致；
- 有最小验证：后端单测或 curl 示例，前端 `npm run build` 或页面截图；
- 不把未实现能力写成“已完成”；stub 必须明确 `TODO` 和后续 Issue；
- 任何出站动作都必须经过 Policy Engine 与 Approval，不允许绕过。

## 7. 协作节奏

- 每周一次 15 分钟同步：上周完成、阻塞、下周计划；
- 阻塞超过半天在 Issue 里标 `blocked`；
- 设计争议先写 1 页 ADR/Issue 方案，再讨论，不在群聊里口头定稿；
- 接口冻结后，字段变更走 ADR/Issue，不在 PR 里静默改。
