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
  return (
    <>
      <header>
        <div className="wrap bar">
          <div className="brand">
            <svg width="34" height="36" viewBox="0 0 36 36" fill="none">
              <path fill="#6146ED" d="M18 1 35 10 18 19 1 10Z" />
              <path fill="#947BFF" d="m1 18 5-3 12 6.4L30 15l5 3-17 9Z" />
              <path fill="#5137CD" d="m1 26 5-3 12 6.4L30 23l5 3-17 9Z" />
            </svg>
            AgentForge
          </div>
          <nav>
            {tabs.map(([name, Icon], i) => (
              <button
                key={name}
                aria-current={i === tab ? "page" : undefined}
                disabled={!!busy}
                onClick={() => go(i)}
              >
                <Icon />
                {name}
                {i === 2 && count > 0 ? <b>{count}</b> : null}
              </button>
            ))}
          </nav>
          <div className="row connection">
            <span className={"dot " + (online ? "on" : "")} />
            {online ? "本地演示" : busy ? "连接中" : "已断开"}
            <span className="user-chip" title={user.username}>
              {user.name} · {user.role_label}
            </span>
            <button
              className="icon"
              aria-label="退出登录"
              title="退出登录"
              onClick={onLogout}
              disabled={!!busy}
            >
              <LogOut />
            </button>
            <button
              className="icon"
              aria-label="刷新数据"
              title="刷新数据"
              onClick={() => act("刷新中", refresh)}
              disabled={!!busy}
            >
              <RefreshCw />
            </button>
          </div>
        </div>
      </header>
      <main className="wrap">
        {busy && (
          <div role="status" className="loading">
            <LoaderCircle />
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
        <fieldset disabled={!!busy}>
          {ws && (
            <div className={"workspace" + (ws.budget.warning ? " warn" : "")}>
              <div>
                <strong>本月模拟费用</strong>{" "}
                <b>${ws.budget.spent.toFixed(4)}</b> / $
                {ws.budget.limit.toFixed(2)}
                <span>待批预留 ${ws.budget.reserved.toFixed(4)}</span>
                {ws.budget.warning && (
                  <strong>预算已使用或预留 80% 以上</strong>
                )}
              </div>
              <div>
                <span>
                  {ws.persistent ? "本机存储 · SQLite" : "临时会话"} ·{" "}
                  {ws.scheduler_error
                    ? "调度异常"
                    : ws.scheduled
                      ? "定时运行中 · UTC"
                      : "定时已暂停"}
                </span>
                <button
                  disabled={!online}
                  onClick={() =>
                    act("更新调度", async () => {
                      if (
                        !ws.scheduled &&
                        !confirm(
                          "启用后，程序打开期间会按 UTC 计划自动运行所有已发布的简报。确认启用？",
                        )
                      )
                        return;
                      setWorkspace(await api.schedule(!ws.scheduled));
                    })
                  }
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
    </>
  );
}

export default function App() {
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
        <section className="card login-card">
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
