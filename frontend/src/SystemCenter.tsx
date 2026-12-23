import { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bell,
  Database,
  Download,
  HardDriveDownload,
  RefreshCw,
  RotateCcw,
  Server,
} from "lucide-react";
import {
  api,
  downloadExport,
  type SystemOverview,
  type User,
} from "./api/client";
import { time, type Act } from "./shared";

function bytes(value: number) {
  if (value < 1024) return value + " B";
  if (value < 1024 * 1024) return (value / 1024).toFixed(1) + " KB";
  return (value / 1024 / 1024).toFixed(2) + " MB";
}

function levelClass(level: string) {
  return level === "error" ? "red" : level === "warning" ? "amber" : "";
}

export default function SystemCenter({ act, user }: { act: Act; user: User }) {
  const [overview, setOverview] = useState<SystemOverview>();
  const [message, setMessage] = useState("");
  const isAdmin = user.role === "admin";
  const canRetry = isAdmin || user.permissions.includes("run:retry");

  async function load() {
    setOverview(await api.systemOverview());
  }

  useEffect(() => {
    void act("加载系统中心", load);
  }, [act]);

  if (!overview) return null;
  const success =
    overview.runs.success_rate === null
      ? "—"
      : (overview.runs.success_rate * 100).toFixed(1) + "%";

  function backup() {
    setMessage("");
    void act("创建备份", async () => {
      const item = await api.createBackup();
      await load();
      setMessage("已创建备份：" + item.name);
    });
  }

  function restore(name: string) {
    if (!confirm("恢复备份会覆盖当前数据库状态，确认继续？")) return;
    setMessage("");
    void act("恢复备份", async () => {
      await api.restoreBackup(name);
      window.location.reload();
    });
  }

  function retry(runId: string) {
    setMessage("");
    void act("重新执行", async () => {
      const run = await api.retryRun(runId);
      await load();
      setMessage("已创建重试运行：" + run.id.slice(0, 8));
    });
  }

  return (
    <>
      <div className="title">
        <div>
          <h1>系统中心</h1>
          <p>
            健康监控、通知、异常分类、失败重试与数据备份。当前为单机本地原型。
          </p>
        </div>
        <div className="row">
          <button onClick={() => act("刷新系统状态", load)}>
            <RefreshCw />
            刷新
          </button>
          <button onClick={() => act("导出数据", downloadExport)}>
            <Download />
            导出 JSON
          </button>
        </div>
      </div>

      {message && <p className="success">{message}</p>}

      <div className="system-cards">
        <section className="card stat-card">
          <Database />
          <div>
            <small>数据库</small>
            <strong>{overview.database.status === "ok" ? "正常" : "异常"}</strong>
            <span>
              {overview.database.status === "ok"
                ? `${bytes(overview.database.size_bytes)} · SQLite`
                : overview.database.error}
            </span>
          </div>
        </section>
        <section className="card stat-card">
          <Server />
          <div>
            <small>调度器</small>
            <strong>
              {overview.scheduler.enabled
                ? overview.scheduler.missed
                  ? "可能漏跑"
                  : "运行中"
                : "已暂停"}
            </strong>
            <span>
              {overview.scheduler.last_tick
                ? "最近 tick " + time(overview.scheduler.last_tick)
                : "尚未 tick"}
            </span>
          </div>
        </section>
        <section className="card stat-card">
          <Activity />
          <div>
            <small>任务成功率</small>
            <strong>{success}</strong>
            <span>
              已投递 {overview.runs.delivered} · 失败 {overview.runs.failed}
            </span>
          </div>
        </section>
        <section className="card stat-card">
          <AlertTriangle />
          <div>
            <small>待审批 / 异常</small>
            <strong>
              {overview.runs.awaiting_approval} / {overview.recent_errors.length}
            </strong>
            <span>最近错误与待处理审批</span>
          </div>
        </section>
      </div>

      <div className="grid system-grid">
        <section className="card">
          <div className="spread">
            <h2>
              <Bell />
              通知中心
            </h2>
            <span className="badge">{overview.notifications.length}</span>
          </div>
          {overview.notifications.length === 0 ? (
            <p className="muted">当前没有待处理通知。</p>
          ) : (
            <ul className="notification-list">
              {overview.notifications.map((item) => (
                <li key={item.id}>
                  <span className={"badge " + levelClass(item.level)}>
                    {item.level === "error"
                      ? "错误"
                      : item.level === "warning"
                        ? "提醒"
                        : "信息"}
                  </span>
                  <div>
                    <strong>{item.title}</strong>
                    <p>{item.message}</p>
                    <small>{time(item.created_at)}</small>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card">
          <h2>
            <HardDriveDownload />
            备份与恢复
          </h2>
          <p className="muted">
            备份保存在 data/backups/；恢复会覆盖当前数据库并重新加载运行状态。
            当前角色：{user.role_label}
            {!isAdmin && "（只有系统管理员可执行备份/恢复）"}
          </p>
          <div className="row">
            <button className="primary" disabled={!isAdmin} onClick={backup}>
              手动备份
            </button>
            <button onClick={() => act("导出数据", downloadExport)}>
              <Download />
              导出 JSON
            </button>
          </div>
          <div className="backup-list">
            {overview.backups.length === 0 ? (
              <p className="muted">暂无备份文件。</p>
            ) : (
              overview.backups.map((item) => (
                <div key={item.name} className="backup-row">
                  <div>
                    <strong>{item.name}</strong>
                    <small>
                      {time(item.created_at)} · {bytes(item.size_bytes)} ·{" "}
                      {item.label === "auto" ? "自动" : "手动"}
                    </small>
                  </div>
                  <button
                    disabled={!isAdmin}
                    onClick={() => restore(item.name)}
                    title="恢复备份"
                  >
                    <RotateCcw />
                    恢复
                  </button>
                </div>
              ))
            )}
          </div>
        </section>
      </div>

      <section className="card error-panel">
        <div className="spread">
          <h2>
            <AlertTriangle />
            最近异常与故障恢复
          </h2>
          <span className="badge">{overview.recent_errors.length}</span>
        </div>
        {overview.recent_errors.length === 0 ? (
          <p className="muted">暂无异常记录。</p>
        ) : (
          <table className="matrix">
            <thead>
              <tr>
                <th>运行</th>
                <th>状态</th>
                <th>分类</th>
                <th>原因</th>
                <th>时间</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {overview.recent_errors.map((item) => (
                <tr key={item.run_id}>
                  <td>
                    <code>{item.run_id.slice(0, 8)}</code>
                    <small>
                      {item.spec_id.slice(0, 8)} · v{item.spec_version}
                    </small>
                  </td>
                  <td>{item.state}</td>
                  <td>
                    <code>{item.category}</code>
                  </td>
                  <td>{item.error}</td>
                  <td>{item.finished_at ? time(item.finished_at) : "—"}</td>
                  <td>
                    {item.retryable ? (
                      <button disabled={!canRetry} onClick={() => retry(item.run_id)}>
                        重试
                      </button>
                    ) : (
                      <span className="muted">不可重试</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}
