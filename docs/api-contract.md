# AgentForge 0.2.0 本地接口

服务默认监听 127.0.0.1 的 8765 端口。[在线接口清单](http://127.0.0.1:8765/openapi.json) 描述字段和方法。JSON 请求须使用 application/json。/health 返回服务标识，其余路径前缀为 /api。应用为单机模拟，仅限本地可信环境。

| 路径和方法 | 输入、输出与约束 |
|---|---|
| POST /specs/draft | prompt 为 1 到 500 字符。返回名称、需求、UTC Cron、工具、L0 至 L2 及所有者。支持部分中英文星期和数字时间，默认每天 08:00 UTC。超出周期性信息简报范围的请求返回 422。 |
| POST /specs，GET /specs，GET /specs/{id} | 新建、列表与当前版本。估价 estimated_cost_usd 按声明工具各调用一次计算。 |
| POST /specs/{id}/revisions，GET /specs/{id}/versions | 保存为下一版本草稿、读取历史。修订草稿会替代当前版本，重新发布后才恢复该简报定时。 |
| POST /specs/{id}/validate | 返回 valid、errors、field_errors 和 estimated_cost_usd。已发布版本重新校验不会降级为草稿。 |
| POST /specs/{id}/dry-run?version=N | 仅限已校验或已发布版本。隔离执行，强制 L1，返回 preview、state、cost_usd、error。不会进入正式审批队列。 |
| POST /specs/{id}/publish，POST /specs/{id}/archive | 发布已校验版本或归档当前简报。归档取消该简报所有待审批运行，历史快照保留。修订、校验、发布、归档均建议携带 version 查询参数。 |
| POST /runs | 传入 spec_id、spec_version、idempotency_key。按已发布版本立即运行，返回 Run。scheduled_at 为时间标记，不是延时执行指令。 |
| POST /runs/{id}/retry | 对 failed / delivery_failed / budget_stopped / expired 运行创建重试运行。 |
| GET /runs，GET /runs/{id}，GET /runs/{id}/trace | 运行列表、详情、按 trace_id 关联的工具调用、决策、审批、成本明细、投递、审计与快照变化。 |
| GET /approvals | 读取审批。单条审批包含 run_id、preview、recipient、policy_reason、content_hash、expires_at、used_at 和 status。运行时独占创建权限。 |
| POST /approvals/{id}/approve 或 /reject | 仅处理有效待审批。批准后重读运行状态判断结果。归档、已使用、已拒绝、已过期或凭据不一致均不允许再投递。 |
| GET /system/schedule-preview?cron=… | 登录后可读。按现有调度器的 UTC 五段 Cron 计算接下来三次执行时间，返回 times 数组，无效或不存在的日期返回 422，不创建任务。 |
| GET /workspace，POST /workspace/schedule | 前者返回 workspace_id、persistent、scheduled、scheduler_error 和 UTC 月账本，后者传入布尔字段 enabled。开关覆盖当前所有已发布简报。 |
| GET /model，PUT /model | 读取/更新模型配置：provider（deepseek / qwen）、model、version、base_url、api_key。响应只返回 api_key_set / api_key_masked；同时返回六工具与模型 API 的兼容性矩阵。保存 Key 后，Builder 草稿与摘要生成会调用对应的 OpenAI-compatible `/chat/completions` 接口；未配置或调用失败时回退到确定性/模板模式。 |
| POST /auth/login，GET /auth/me，POST /auth/logout | 本地演示账号登录、当前用户、退出；角色为 owner / approver / admin。 |
| GET /auth/users | 返回角色权限与演示账号列表（不含密码）。 |
| GET /system/overview | 返回数据库/调度器健康、任务成功率、最近异常、通知、备份列表。 |
| GET/POST /system/backups，POST /system/restore | 备份列表、手动备份与恢复。 |
| GET /system/export | 导出 Spec、运行、审批、Trace、审计与成本账本的 JSON。 |

404 表示记录不存在，405 表示方法不可用，409 表示版本、审批或幂等冲突，422 表示输入无效。业务校验也可能以 200 返回 valid=false。模拟费用以美元计，不会实际扣款。
