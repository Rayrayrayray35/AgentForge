# 功能需求追踪矩阵

> **历史基线（2026-12-23 / 531d457）**：FR-01 缺失、FR-06 范围拒绝 0/30 等结论已被后续提交更新；最新状态见 [POC Evaluation](../final/POC_EVALUATION.md)、[Prototype](../final/PROTOTYPE.md) 和刷新后的 `evidence/scope.csv`。

[返回验收索引](README.md) · [原始 SDD 附录 B](../reference/AgentForge_SDD_PartII.docx) · [测试结果](TEST.md) · [测试明细](evidence/tests.csv) · [用户任务](uat/README.md)

以 0.2.0 的单机行为判断。**已验证**表示本行核心行为有本机测试证据，**部分**表示仅覆盖部分路径或缺正式验收，**缺失**表示核心能力尚未提供。测试名指向测试文件；相关防护测试仅能解释已有边界。M 编号沿用 SDD，链接指向本次重绘的对应视图。缺失项标注最近的设计位置，破折号表示没有对应实现或测试。

| 编号 | 用例 | 验收行为 | 模型与实现 | 测试定位 | 本地结论及缺口 |
|---|---|---|---|---|---|
| FR-01 | UC-01 | 注册、登录与角色隔离 | [M01](models/M01.png) · — | — | **缺失**。无账户和角色边界。补成员隔离、管理员 MFA 与失败限流。 |
| FR-02 | UC-02 | 500 字符内描述需求 | [M11](models/M11.png) · [specs](../../backend/app/api/routes/specs.py) | [test_cron_and_prompt](../../backend/tests/test_desktop.py) | **已验证**。501 字符被拒，界面有计数器。另见 U1。 |
| FR-03 | UC-02 | 展示五个提取槽位 | [M11](models/M11.png) · [builder](../../backend/app/services/builder.py) | [test_cron_and_prompt](../../backend/tests/test_desktop.py) | **部分**。可提取部分时间和工具，缺独立 SlotSet、缺项和置信提示。 |
| FR-04 | UC-03 | 最多三次澄清 | [M01](models/M01.png) · — | — | **缺失**。缺对话状态。用含糊时间与缺失来源检验追问上限。 |
| FR-05 | UC-04 | 生成并保存 v1 | [M11](models/M11.png) · [specs](../../backend/app/api/routes/specs.py) | [test_draft_create_validate_publish](../../backend/tests/test_specs_api.py) | **已验证**。模板可生成首版。真实模型仍待接入。 |
| FR-06 | UC-04 | 工具限制与范围拒绝 | [M10](models/M10.png) · [validator](../../backend/app/services/validator.py) | [test_closed_catalogue_has_six_tools](../../backend/tests/test_validator.py) | **部分**。工具检查通过，范围拒绝 0/30。见 D1。 |
| FR-07 | UC-05 | 来源可达性及 robots.txt | [M09-target](models/M09-target.png) · [ssrf](../../backend/app/tools/ssrf.py) | [test_validate_redirect_revalidates_target](../../backend/tests/test_ssrf_gateway.py) | **缺失**。现有测试只证明地址保护，不覆盖真实来源许可。 |
| FR-08 | UC-05 | 发布前估价 | [M11](models/M11.png) · [validator](../../backend/app/services/validator.py) | [test_restart_and_approval_once](../../backend/tests/test_desktop.py) | **部分**。50 对模拟工具费吻合，缺令牌估算与真实账单。 |
| FR-09 | UC-06 | 修订、版本对比与重验 | [Spec-state](models/Spec-state.png) · [Studio](../../frontend/src/Studio.tsx) | [test_unpublished_missing_and_pinned_spec_versions](../../backend/tests/test_runtime_api.py) | **部分**。验证了版本锁定。变更字段可见性需 U3 人工核查。 |
| FR-10 | UC-07 | 隔离试跑及前三次审批 | [M13](models/M13.png) · [worker](../../backend/app/services/worker.py) | [test_l2_owner_only_spec_auto_delivers_through_api](../../backend/tests/test_runtime_api.py) | **已验证**。同版本三次干净投递后才可自动批准。试跑不入正式队列。 |
| FR-11 | UC-08 | 按 UTC 调度且同槽去重 | [M12](models/M12.png) · [scheduler](../../backend/app/services/scheduler.py) | [test_runtime_tick_enqueues_per_slot_idempotently](../../backend/tests/test_runtime_api.py) | **部分**。单机同分钟去重。待多实例故障注入与抖动实测。 |
| FR-12 | UC-08 | 执行预算与超时 | [M12](models/M12.png) · [orchestrator](../../backend/app/services/orchestrator.py) | [test_run_budget_enforces_deadline_and_tool_limits](../../backend/tests/test_orchestrator.py) | **部分**。检查步数、次数与截止时间。缺阻塞调用下端到端硬超时证据。 |
| FR-13 | UC-08 | 快照差异与逐条引用 | [M15](models/M15.png) · [gateway](../../backend/app/tools/gateway.py) | [test_gateway_diff_snapshot_is_deterministic](../../backend/tests/test_ssrf_gateway.py) | **部分**。差异可重放。需 60 页双人标注与原文片段映射。 |
| FR-14 | UC-09 | 24 小时单次审批及投递 | [M13](models/M13.png) · [delivery](../../backend/app/services/delivery.py) | [test_expired_approval_marks_run_expired_and_blocks_approve](../../backend/tests/test_runtime_api.py) | **部分**。已验证过期和模拟单次投递。缺真实收件人和回执确认。 |
| FR-15 | UC-10 | 查询运行和 Trace | [M15](models/M15.png) · [Records](../../frontend/src/Records.tsx) | [test_published_spec_run_awaits_approval_then_approves_and_delivers_once](../../backend/tests/test_runtime_api.py) | **已验证**。可追溯锁定版本、调用、审批及费用。见 U4。 |
| FR-16 | UC-11 | 月预算、预警与停止 | [M15](models/M15.png) · [budget](../../backend/app/services/budget.py) | [test_gate_and_monthly_cap](../../backend/tests/test_desktop.py) | **部分**。按工作区预留和封顶。待按账户分账并验证跨月。 |
| FR-17 | UC-12 | 停止与取消 | [M14-local](models/M14-local.png) · [runtime](../../backend/app/services/runtime.py) | [test_schedule_archive_and_history](../../backend/tests/test_desktop.py) | **部分**。归档可取消待批。未覆盖已开始执行的强制停止。 |
| FR-18 | UC-13 | 管理工具与策略版本 | [M01](models/M01.png) · [catalogue](../../backend/app/tools/catalogue.py) | — | **缺失**。仅静态目录。缺管理员变更、版本及审计入口。 |
| FR-19 | 全部 | 追加审计与出站凭据 | [M13](models/M13.png) · [storage](../../backend/app/services/storage.py) | [test_restart_and_approval_once](../../backend/tests/test_desktop.py) | **部分**。本机可恢复审计。不能证明防篡改、全路径覆盖或留存周期。 |
| FR-20 | UC-12 | 导出、删除与保留策略 | [M15](models/M15.png) · — | — | **缺失**。归档保留历史。需删除作业、导出与时限验证。 |
| FR-21 | UC-08/09 | 唯一终态及执行证据 | [M14-target](models/M14-target.png) · [runtime](../../backend/app/services/runtime.py) | [test_restart_and_approval_once](../../backend/tests/test_desktop.py) | **部分**。批准样例终态事件唯一。未覆盖全部八终态及异常账本。 |
| FR-22 | UC-09 | 审批显示状态和原因 | [M13](models/M13.png) · [Records](../../frontend/src/Records.tsx) | [浏览器测试](../../frontend/smoke.mjs) | **部分**。已显示，部分策略原因仍为英文。可理解性待 U4 访谈。 |

## 跨需求核验路径

- **新建与发布**。FR-02 → 05 → 06 → 08 → 10。以 [工作室](../ui/studio.png) 显示的工具和估价为起点，检查试跑没有新增正式运行。
- **执行与审批**。FR-11 → 12 → 13 → 14 → 22。对照 [时间线](../ui/runs.png)、[预览](../ui/approvals.png) 和 [差异](../ui/diff.png)。逐条引用仍需真实来源。
- **追责与取消**。FR-15 → 16 → 17 → 19 → 21。按 trace_id 核对批准前后调用、费用和终态，归档后再尝试批准应返回 409。

一次本机通过不能替代配套非功能指标。详见 [非功能验收基线](NFR.md)。
