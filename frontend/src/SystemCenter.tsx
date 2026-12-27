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
import { StateBadge, time, type Act } from "./shared";
import { Skeleton, useConfirm, useToast } from "./ui";

function bytes(value: number) {
  if (value < 1024) return value + " B";
  if (value < 1024 * 1024) return (value / 1024).toFixed(1) + " KB";
  return (value / 1024 / 1024).toFixed(2) + " MB";
}

function levelClass(level: string) {
  return level === "error" ? "red" : level === "warning" ? "amber" : "";
}

const categoryLabels: Record<string, string> = {
  none: "无",
  budget: "预算限制",
  timeout: "执行超时",
  rate_limit: "请求限流",
  security: "安全策略",
  approval: "审批拦截",
  delivery: "投递失败",
  spec: "简报配置",
  runtime: "运行异常",
  tool: "工具调用",
  other: "其他",
};

import type { Run } from "./api/client";
function WeekTrend({ runs }: { runs: Run[] }) {
  const date = new Date();
  const days = Array.from({ length: 7 }, (_, i) => {
    const key = new Date(
      date.getTime() - (6 - i) * 86400000,
    ).toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
    return { key, total: 0, failed: 0, cost: 0 };
  });
  for (const r of runs) {
    const start = r.started_at || r.scheduled_at;
    if (!start) continue;
    const key = new Date(start).toLocaleDateString("sv-SE", {
      timeZone: "Asia/Shanghai",
    });
    const d = days.find((d) => d.key === key);
    if (d) {
      d.total++;
      d.cost += r.cost_usd;
      if (["failed", "delivery_failed"].includes(r.state)) d.failed++;
    }
  }
  const max = Math.max(1, ...days.map((d) => d.total));
  return (
    <section className="card week-trend">
      <h2>近七天运行趋势</h2>
      <small>
        北京时间 · 共 {days.reduce((n, d) => n + d.total, 0)} 次运行，失败{" "}
        {days.reduce((n, d) => n + d.failed, 0)} 次 · 模拟费用 $
        {days.reduce((n, d) => n + d.cost, 0).toFixed(4)}
      </small>
      <div>
        {days.map((d) => (
          <span
            key={d.key}
            title={
              d.key + " · 失败 " + d.failed + " 次 · $" + d.cost.toFixed(4)
            }
          >
            {d.total}
            <i style={{ height: 2 + (48 * d.total) / max }} />
            <small>{d.key.slice(5)}</small>
          </span>
        ))}
      </div>
    </section>
  );
}
export default function SystemCenter({
  act,
  user,
  runs,
  refresh,
}: {
  act: Act;
  user: User;
  runs: Run[];
  refresh: () => Promise<void>;
}) {
  const confirm = useConfirm();
  const toast = useToast();
  const [overview, setOverview] = useState<SystemOverview>();
  const isAdmin = user.role === "admin";
  const canRetry = isAdmin || user.permissions.includes("run:retry");

  async function load() {
    setOverview(await api.systemOverview());
  }

  useEffect(() => {
    void act("加载系统中心", load);
  }, [act]);

  if (!overview) {
    return (
      <>
        <div className="title">
          <div>
            <h1>系统中心</h1>
            <p>
              健康监控、通知、异常分类、失败重试与数据备份。当前为单机本地原型。
            </p>
          </div>
        </div>
        <div className="system-cards">
          {[0, 1, 2, 3].map((i) => (
            <section className="card stat-card" key={i}>
              <Skeleton lines={2} />
            </section>
          ))}
        </div>
        <div className="grid system-grid">
          <section className="card">
            <Skeleton lines={4} />
          </section>
          <section className="card">
            <Skeleton lines={4} />
          </section>
        </div>
      </>
    );
  }
  const success =
    overview.runs.success_rate === null
      ? "—"
      : (overview.runs.success_rate * 100).toFixed(1) + "%";

  function backup() {
    void act("创建备份", async () => {
      const item = await api.createBackup();
      await load();
      toast("已创建备份：" + item.name, "success");
    });
  }

  async function restore(name: string) {
    const ok = await confirm({
      title: "恢复备份？",
      message: `恢复「${name}」会覆盖当前数据库状态并重新加载运行状态，操作前会自动备份当前数据。`,
      confirmLabel: "恢复备份",
      tone: "danger",
    });
    if (!ok) return;
    await act("恢复备份", async () => {
      await api.restoreBackup(name);
      window.location.reload();
    });
  }

  function retry(runId: string) {
    void act("重新执行", async () => {
      const run = await api.retryRun(runId);
      await refresh();
      await load();
      toast("已创建重试运行：" + run.id.slice(0, 8), "success");
    });
  }

  async function exportData() {
    await act("导出数据", async () => {
      await downloadExport();
      toast("已开始下载数据导出", "success");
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
        <div className="row title-actions">
          <button onClick={() => act("刷新系统状态", load)}>
            <RefreshCw />
            刷新
          </button>
          <button onClick={() => void exportData()}>
            <Download />
            导出 JSON
          </button>
        </div>
      </div>

      <div className="system-cards">
        <section className="card stat-card">
          <span className="stat-icon">
            <Database />
          </span>
          <div className="stat-body">
            <small>数据库</small>
            <strong>
              {overview.database.status === "ok" ? "正常" : "异常"}
            </strong>
            <span>
              {overview.database.status === "ok"
                ? `${bytes(overview.database.size_bytes)} · SQLite`
                : overview.database.error}
            </span>
          </div>
        </section>
        <section className="card stat-card">
          <span className="stat-icon">
            <Server />
          </span>
          <div className="stat-body">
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
          <span className="stat-icon">
            <Activity />
          </span>
          <div className="stat-body">
            <small>已结束任务投递率</small>
            <strong>{success}</strong>
            <span>
              模拟投递 {overview.runs.delivered} · 未投递 {overview.runs.failed}
              （含拒绝或取消）
            </span>
          </div>
        </section>
        <section className="card stat-card">
          <span className="stat-icon">
            <AlertTriangle />
          </span>
          <div className="stat-body">
            <small>待审批 / 异常</small>
            <strong>
              {overview.runs.awaiting_approval} /{" "}
              {overview.recent_errors.length}
            </strong>
            <span>最近错误与待处理审批</span>
          </div>
        </section>
      </div>

      <WeekTrend runs={runs} />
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
            <button
              className="primary"
              disabled={!isAdmin}
              onClick={backup}
              title={!isAdmin ? "仅系统管理员可执行备份" : undefined}
            >
              手动备份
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
                    onClick={() => void restore(item.name)}
                    title={!isAdmin ? "仅系统管理员可恢复备份" : "恢复备份"}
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
          <div className="table-wrap">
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
                    <td>
                      <StateBadge state={item.state} />
                    </td>
                    <td>
                      <span className="category-tag" title={item.category}>
                        {categoryLabels[item.category] || item.category}
                      </span>
                    </td>
                    <td>{item.error}</td>
                    <td>{item.finished_at ? time(item.finished_at) : "—"}</td>
                    <td>
                      {item.retryable ? (
                        <button
                          disabled={!canRetry}
                          title={!canRetry ? "当前角色无重试权限" : undefined}
                          onClick={() => retry(item.run_id)}
                        >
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
          </div>
        )}
      </section>
    </>
  );
}
