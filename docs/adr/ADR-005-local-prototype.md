# ADR-005 本地单进程原型

依据 SDD 第 4.3 节与附录 B。本机版使用 SQLite 事务保存版本、运行、待审批内容、快照、调度去重键及追加式账本。限单进程，默认暂停定时运行，开启后按 UTC 分钟检查，不补跑关机时段。目标部署依旧为 PostgreSQL、Redis 和独立 Worker。

发布前可用 POST /api/specs/{id}/dry-run?version=N 隔离试跑。变更接口接受 version 参数，旧版本冲突返回 409。归档取消待审批，不改历史发布快照。禁止独立创建审批。审批绑定版本、运行、收件人和完整预览，L2 本机 owner 仅在同一版本三次干净投递后可自动模拟投递。

GET /api/workspace 返回单机本月模拟预算、调度与存储状态。POST /api/workspace/schedule 接受 enabled。预算限制按本机工作区计算，费用以工具表为准，预留待批投递费。GET /api/runs/{id}/trace 增加对应审计事件。
