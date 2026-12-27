import { useEffect, useState, useCallback } from "react";
import {
  PanelsTopLeft,
  Activity,
  Inbox,
  Cpu,
  Server,
  LogOut,
  RefreshCw,
  LoaderCircle,
  AlertTriangle,
  X,
} from "lucide-react";
import {
  api,
  clearToken,
  getToken,
  type Workspace,
  explain,
  type Approval,
  type Run,
  type Spec,
  type User,
} from "./api/client";
import { useClock, type Act } from "./shared";
import { BrandMark, ConfirmProvider, ToastProvider, useConfirm, useToast } from "./ui";
import Studio from "./Studio";
import Records from "./Records";
import ModelConfig from "./ModelConfig";
import SystemCenter from "./SystemCenter";
import Login from "./Login";

const tabs = [
  ["简报工作室", PanelsTopLeft],
  ["运行记录", Activity],
  ["审批队列", Inbox],
  ["模型设置", Cpu],
  ["系统中心", Server],
] as const;

function Workspace({ user, onLogout }: { user: User; onLogout: () => void }) {
  const confirm = useConfirm();
  const toast = useToast();
  const [tab, setTab] = useState(0),
    [focus, setFocus] = useState("");
  const [specs, setSpecs] = useState<Spec[]>([]),
    [runs, setRuns] = useState<Run[]>([]),
    [approvals, setApprovals] = useState<Approval[]>([]);
  const [busy, setBusy] = useState("连接服务"),
    [error, setError] = useState(""),
    [online, setOnline] = useState(false);
  const [ws, setWorkspace] = useState<Workspace>();
  const [rev, setRev] = useState(0);
  const now = useClock();
  const locked = !!busy && busy !== "刷新中" && busy !== "加载中";
  const count = approvals.filter(
    (a) =>
      a.status === "pending" &&
      !a.used_at &&
      (!a.expires_at || Date.parse(a.expires_at) > now),
  ).length;
  const refresh = useCallback(async () => {
    try {
      const [s, r, a, w] = await Promise.all([
        api.specs(),
        api.runs(),
        api.approvals(),
        api.workspace(),
      ]);
      setWorkspace(w);
      setSpecs(s.reverse());
      setRuns(r.reverse());
      setApprovals(a.reverse());
      setOnline(true);
      setRev((v) => v + 1);
    } catch (e) {
      setOnline(false);
      throw e;
    }
  }, []);
  const act: Act = useCallback(async (label, action) => {
    setBusy(label);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(explain(e));
    } finally {
      setBusy("");
    }
  }, []);
  useEffect(() => {
    void act("加载中", refresh);
  }, [act, refresh]);
  useEffect(() => {
    if (!ws?.scheduled || busy || !online) return;
    const timer = setInterval(() => {
      if (!document.hidden) void refresh().catch((e) => setError(explain(e)));
    }, 30000);
    return () => clearInterval(timer);
  }, [ws?.scheduled, busy, online, refresh]);
  async function go(index: number, id = "") {
    setFocus(id);
    setTab(index);
    window.scrollTo(0, 0);
    if (index !== 0) await act("刷新中", refresh);
  }
  async function toggleSchedule() {
    if (!ws) return;
    if (!ws.scheduled) {
      const ok = await confirm({
        title: "启用定时运行？",
        message: "启用后，程序打开期间会按 UTC 计划自动运行所有已发布的简报。",
        confirmLabel: "启用定时",
        tone: "primary",
      });
      if (!ok) return;
    }
    await act("更新调度", async () => {
      const next = await api.schedule(!ws.scheduled);
      setWorkspace(next);
      toast(next.scheduled ? "定时运行已启用" : "定时运行已暂停", "success");
    });
  }
  const budgetLimit = ws ? Math.max(ws.budget.limit, 0.0001) : 1;
  const spentPct = ws
    ? Math.min(100, Math.max(0, (ws.budget.spent / budgetLimit) * 100))
    : 0;
  const reservedPct = ws
    ? Math.min(
        100 - spentPct,
        Math.max(0, (ws.budget.reserved / budgetLimit) * 100),
      )
    : 0;
  const today = new Intl.DateTimeFormat("zh-CN", {
    month: "long",
    day: "numeric",
    weekday: "short",
  }).format(now);

  return (
    <div className="app-shell">
      <aside className="rail">
        <div className="rail-top">
          <div className="brand">
            <BrandMark size={23} />
            <span className="brand-text">
              AgentForge
              <small>Studio</small>
            </span>
          </div>
          <p className="rail-note">受控简报工作区</p>
        </div>
        <nav className="nav-segment nav-rail" aria-label="主导航">
          {tabs.map(([name, Icon], i) => (
            <button
              key={name}
              aria-current={i === tab ? "page" : undefined}
              disabled={locked}
              onClick={() => go(i)}
            >
              <Icon />
              <span>{name}</span>
              {i === 2 && count > 0 ? <b>{count}</b> : null}
            </button>
          ))}
        </nav>
        <div className="rail-foot">
          <span
            className="status-pill"
            title={online ? "本地演示" : busy ? "连接中" : "已断开"}
          >
            <span className={"dot " + (online ? "on" : "")} />
            <span className="status-text">
              {online ? "本地演示" : busy ? "连接中" : "已断开"}
            </span>
          </span>
          <span className="user-chip" title={user.username}>
            <span className="avatar">{user.name.slice(0, 1)}</span>
            <span className="user-meta">
              <strong>{user.name}</strong>
              <small>{user.role_label}</small>
            </span>
          </span>
          <div className="rail-actions row">
            <button
              className="icon"
              aria-label="刷新数据"
              title="刷新数据"
              onClick={() => act("刷新中", refresh)}
              disabled={!!busy}
            >
              <RefreshCw />
            </button>
            <button
              className="icon"
              aria-label="退出登录"
              title="退出登录"
              onClick={onLogout}
              disabled={!!busy}
            >
              <LogOut />
            </button>
          </div>
        </div>
      </aside>
      <div className="shell-body">
        <header className="topbar">
          <div className="topbar-inner">
            <div className="crumb">
              <span>工作区</span>
              <b>/</b>
              <strong>{tabs[tab][0]}</strong>
            </div>
            <div className="topbar-date">{today}</div>
          </div>
        </header>
        <main className="wrap">
        {busy && (
          <div role="status" className="loading">
            <LoaderCircle className="spin" />
            {busy}…
          </div>
        )}
        {error && (
          <div role="alert" className="notice">
            <AlertTriangle />
            {error}
            <button
              className="icon"
              aria-label="关闭提示"
              onClick={() => setError("")}
            >
              <X />
            </button>
          </div>
        )}
        <fieldset disabled={locked}>
          {ws && (
            <div className={"workspace" + (ws.budget.warning ? " warn" : "")}>
              <div className="budget-block">
                <div className="budget-head">
                  <span className="eyebrow">本月模拟费用</span>
                  <span className="budget-amount">
                    <b>${ws.budget.spent.toFixed(4)}</b> / $
                    {ws.budget.limit.toFixed(2)}
                  </span>
                </div>
                <div
                  className="progress"
                  role="img"
                  aria-label={`预算已使用 ${spentPct.toFixed(0)}%`}
                >
                  <span
                    className="progress-used"
                    style={{ width: spentPct + "%" }}
                  />
                  <span
                    className="progress-reserved"
                    style={{ width: reservedPct + "%" }}
                  />
                </div>
                <div className="budget-meta">
                  <span>待批预留 ${ws.budget.reserved.toFixed(4)}</span>
                  {ws.budget.warning && (
                    <strong>预算已使用或预留 80% 以上</strong>
                  )}
                </div>
              </div>
              <div className="workspace-status">
                <div className="status-lines">
                  <span>
                    {ws.persistent ? "本机存储 · SQLite" : "临时会话"}
                  </span>
                  <span>
                    {ws.scheduler_error
                      ? "调度异常"
                      : ws.scheduled
                        ? "定时运行中 · UTC"
                        : "定时已暂停"}
                  </span>
                </div>
                <button
                  disabled={!online || locked}
                  onClick={() => void toggleSchedule()}
                >
                  {ws.scheduled ? "暂停定时" : "启用定时"}
                </button>
              </div>
            </div>
          )}
          <div hidden={tab !== 0}>
            <Studio {...{ specs, act, refresh, go }} />
          </div>
          {tab !== 0 && tab !== 3 && tab !== 4 && (
            <Records
              key={tab + focus}
              {...{
                specs,
                runs,
                approvals,
                act,
                refresh,
                go,
                focus,
                now,
                rev,
                online,
                canApprove:
                  user.role === "admin" ||
                  user.permissions.includes("approval:decide"),
              }}
              review={tab === 2}
            />
          )}
          {tab === 3 && <ModelConfig act={act} />}
          {tab === 4 && <SystemCenter act={act} user={user} />}
        </fieldset>
        <footer>
          使用模拟数据源和模拟投递。
          {ws?.persistent ? "记录保存在本机。" : "临时会话重启后清空。"}
          定时任务仅在程序开启期间运行。
        </footer>
        </main>
      </div>
    </div>
  );
}

function AppContent() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    if (!getToken()) {
      setChecking(false);
      return;
    }
    api
      .me()
      .then((result) => setUser(result.user))
      .catch(() => clearToken())
      .finally(() => setChecking(false));
  }, []);

  if (checking) {
    return (
      <main className="login-page">
        <section className="card login-card login-checking">
          <LoaderCircle className="spin" />
          <p>正在检查登录状态…</p>
        </section>
      </main>
    );
  }
  if (!user) return <Login onLogin={setUser} />;

  return (
    <Workspace
      user={user}
      onLogout={() => {
        void api.logout().catch(() => undefined);
        clearToken();
        setUser(null);
      }}
    />
  );
}

export default function App() {
  return (
    <ToastProvider>
      <ConfirmProvider>
        <AppContent />
      </ConfirmProvider>
    </ToastProvider>
  );
}