# 模型图册

[验收索引](../README.md) · [功能追踪](../RTM.md) · [字段与接口](../../api-contract.md)

图号沿用 [SDD 第 3 节](../../reference/AgentForge_SDD_PartII.docx)。以下为针对 0.2.0 的重绘及对照图。M01 和标注 target 的图反映设计目标；其余按当前代码建模。使用蓝色表示业务对象，青色表示执行服务，橙色提示人工决策或信任边界。各图中的图例优先。

| 点击查看 PNG | 读图要点 | 可编辑源码与矢量图 |
|---|---|---|
| [用例与系统边界](M01.png) | 成员继承访客能力，管理员独立。身份和管理入口仍是设计目标。 | [M01](M01.puml) · [SVG](M01.svg) |
| [领域类](M10.png) | 从简报版本跟踪到运行、审批、投递与策略复查。 | [M10](M10.puml) · [SVG](M10.svg) |
| [逻辑 ER](M15.png) | 按 spec_id 与 spec_version 找版本，按 trace_id 对账。 | [M15](M15.puml) · [SVG](M15.svg) |
| [配置状态机](Spec-state.png) | 修改创建新版本，归档保留历史。 | [Spec-state](Spec-state.puml) · [SVG](Spec-state.svg) |
| [创建与发布时序](M11.png) | 首次保存、修订、校验失败与隔离试跑。 | [M11](M11.puml) · [SVG](M11.svg) |
| [运行时序](M12.png) | 幂等键、预算预检、工具调用与策略分流。 | [M12](M12.puml) · [SVG](M12.svg) |
| [审批时序](M13.png) | 失效、拒绝、复查、一次性核销及模拟投递。 | [M13](M13.puml) · [SVG](M13.svg) |
| [本机运行状态机](M14-local.png) | 七个终态，待审批属于活动状态。 | [M14-local](M14-local.puml) · [SVG](M14-local.svg) |
| [目标运行状态机](M14-target.png) | SDD 表 11 的八个终态与降级分支。 | [M14-target](M14-target.puml) · [SVG](M14-target.svg) |
| [本机部署](M09-local.png) | 浏览器、本机服务进程、内存队列和 SQLite。 | [M09-local](M09-local.puml) · [SVG](M09-local.svg) |
| [目标部署](M09-target.png) | 多实例 API、独立 Worker、Redis、PostgreSQL、对象存储与出口代理。 | [M09-target](M09-target.puml) · [SVG](M09-target.svg) |

## 从逻辑实体到 SQLite

![简报版本、运行、审批及账本](M15.png)

[Store](../../../backend/app/services/storage.py) 只创建下列三张表。ER 图中的实体是业务视图，不能直接按同名关系表查询。

| 物理表 | 主键与列 | 写入和恢复规则 |
|---|---|---|
| checkpoint | id INTEGER 固定为 1，payload TEXT 非空 | 保存当前版本、历史、运行、审批、上下文、轨迹、快照、去重键、积压消息与调度开关。每次存储替换整个 JSON 对象。 |
| audit | seq INTEGER 主键，trace_id TEXT，payload TEXT 非空 | 追加未保存的事件。工作区与配置事件可使用非运行标识。 |
| ledger | seq INTEGER 主键，trace_id TEXT，payload TEXT 非空 | 追加费用条目。按相同 trace_id 汇总 amount_usd，对照运行总额。 |

三个写入处于同一 SQLite 事务中。没有数据库外键或防篡改保证。生产迁移需单独设计关系约束、事务与留存任务。

## 状态差异

![本机运行状态机](M14-local.png)

[目标图](M14-target.png) 将 synthesised、policy_check、approved 和 delivering 单独建模。当前 Run.state 不公开这些中间值，approved 属于审批记录。degraded 存在于轨迹标记，原型缺少无可交付结果时的 aborted_degraded。当前 cancelled 对应归档取消待审批，目标表 11 描述的是启动前暂停或删除。不要将“暂停定时”解释成停止所有出站。

## 重绘

在本目录安装可用的 Java 环境后，指定本地 PlantUML JAR 路径。基线用 Java 11、PlantUML 1.2025.4、Graphviz 2.44.1 和 Microsoft YaHei。系统没有该字体时，在 [公共样式](style.iuml) 中指定可用中文字体。

```powershell
java -jar $env:PLANTUML_JAR -charset UTF-8 -nometadata -failfast2 -tsvg '*.puml'
java -jar $env:PLANTUML_JAR -charset UTF-8 -nometadata -failfast2 -tpng '*.puml'
```

更新状态时同时核对 [枚举](../../../backend/app/models/schemas.py)、[状态显示](../../../frontend/src/shared.tsx) 和 [测试报告](../TEST.md)。
