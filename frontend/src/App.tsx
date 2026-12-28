import { ActivityPanel } from "./ActivityPanel";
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
import { useClock, labels, type Act } from "./shared";
import {
  BrandMark,
  ConfirmProvider,
  ToastProvider,
  useConfirm,
  useToast,
} from "./ui";
import Studio from "./Studio";
import Records from "./Records";
import ModelConfig from "./ModelConfig";
import SystemCenter from "./SystemCenter";
import Login from "./Login";

import { useRef } from "react";
import {
  House,
  Newspaper,
  History,
  Layers,
  Plus,
  Bell,
  Search,
  Moon,
  Sun,
  Settings2,
  ChevronRight,
} from "lucide-react";
import { type SystemOverview, ApiError } from "./api/client";
import Home from "./Home";

document.documentElement.dataset.font =
  localStorage.getItem("af.font") || "standard";
const tabs = [
  [5, "今天", House],
  [6, "我的简报", Newspaper],
  [2, "审批", Inbox],
  [1, "运行记录", History],
] as const;
const routes = [
  "editor",
  "history",
  "review",
  "model",
  "system",
  "today",
  "briefs",
];
function applyTheme(value: string) {
  const dark =
    value === "dark" ||
    (value === "system" && matchMedia("(prefers-color-scheme:dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document
    .querySelector('meta[name="theme-color"]')
    ?.setAttribute("content", dark ? "#101119" : "#f3f5fa");
}
applyTheme(localStorage.getItem("af.theme") || "system");
matchMedia("(prefers-color-scheme:dark)").addEventListener("change", () =>
  applyTheme(localStorage.getItem("af.theme") || "system"),
);
function Workspace({
  user,
  onLogout,
}: {
  user: User;
  onLogout: (expired?: boolean) => void;
}) {
  const confirm = useConfirm();
  const toast = useToast();
  const admin = user.role === "admin";
  const initial = admin ? "管" : user.role === "approver" ? "审" : "我";
  const canEdit = user.permissions.includes("spec:write"),
    canApprove = user.permissions.includes("approval:decide");
  const [overview, setOverview] = useState<SystemOverview>();
  function route() {
    const [name, id = ""] = location.hash.slice(1).split("/");
    const index = routes.indexOf(name);
    return {
      tab:
        index < 0 || (!admin && (index === 3 || index === 4))
          ? user.role === "approver"
            ? 2
            : 5
          : index,
      focus: id,
    };
  }
  const [{ tab, focus }, navigate] = useState(route);
  useEffect(() => {
    const handle = () => navigate(route());
    window.addEventListener("hashchange", handle);
    return () => window.removeEventListener("hashchange", handle);
  }, []);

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
  const pending = approvals
    .filter(
      (a) =>
        a.status === "pending" &&
        !a.used_at &&
        (!a.expires_at || Date.parse(a.expires_at) > now),
    )
    .sort((a, b) => (a.expires_at || "").localeCompare(b.expires_at || ""));
  const count = pending.length;
  const refresh = useCallback(async () => {
    try {
      const [s, r, a, w, o] = await Promise.all([
        api.specs(),
        api.runs(),
        api.approvals(),
        api.workspace(),
        api.systemOverview().catch(() => undefined),
      ]);
      setWorkspace(w);
      setOverview(o);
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
  const act: Act = useCallback(
    async (label, action) => {
      setBusy(label);
      setError("");
      try {
        await action();
      } catch (e) {
        if (e instanceof ApiError && e.code === 401) {
          onLogout(true);
          return;
        }
        if (e instanceof TypeError) setOnline(false);
        setError(explain(e));
        window.scrollTo(0, 0);
        document.querySelector(".content")?.scrollTo(0, 0);
      } finally {
        setBusy("");
      }
    },
    [onLogout],
  );
  useEffect(() => {
    void act("加载中", refresh);
  }, [act, refresh]);
  useEffect(() => {
    if (busy) return;
    if (!online) {
      let active = true;
      const timer = setInterval(async () => {
        try {
          const signal = AbortSignal.timeout(2000);
          const r = await fetch("/health", { signal, cache: "no-store" });
          if (!active || !r.ok) return;
          clearInterval(timer);
          await act("刷新中", async () => {
            await refresh();
            window.dispatchEvent(new Event("af:reconnected"));
          });
        } catch {
          /* keep polling while the tray restarts */
        }
      }, 3000);
      return () => {
        active = false;
        clearInterval(timer);
      };
    }
    const check = () => {
      if (!document.hidden)
        void refresh().catch((e) => {
          if (e instanceof ApiError && e.code === 401) onLogout(true);
          else setError(explain(e));
        });
    };
    const timer = setInterval(check, 30000);
    let live = true;
    const ping = setInterval(async () => {
      if (document.hidden) return;
      try {
        const r = await fetch("/health", {
          cache: "no-store",
          signal: AbortSignal.timeout(3000),
        });
        if (!r.ok) throw new Error();
      } catch {
        if (live) {
          setOnline(false);
          setError(
            "本地服务暂时无法连接。请检查托盘中的 AgentForge，或重新打开程序。",
          );
        }
      }
    }, 6000);
    document.addEventListener("visibilitychange", check);
    return () => {
      live = false;
      clearInterval(ping);
      clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
    };
  }, [busy, online, refresh, onLogout, act]);
  async function go(index: number, id = "") {
    dialog.current?.close();
    if (
      tab === 3 &&
      index !== 3 &&
      document.querySelector("[data-model-dirty]")
    ) {
      if (
        !(await confirm({
          title: "离开模型设置？",
          message: "未保存的模型配置会丢失。",
          tone: "danger",
          confirmLabel: "放弃更改",
        }))
      )
        return;
    }
    const hash = "#" + routes[index] + (id ? "/" + id : "");
    if (location.hash !== hash) history.pushState(null, "", hash);
    navigate(route());
    window.scrollTo(0, 0);
    document.querySelector(".content")?.scrollTo(0, 0);
    if (!busy) await act("刷新中", refresh);
  }
  async function toggleSchedule() {
    if (!ws || !admin) return;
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

  const [panel, setPanel] = useState(""),
    [query, setQuery] = useState("");
  const [theme, setTheme] = useState(
    localStorage.getItem("af.theme") || "system",
  );
  const dialog = useRef<HTMLDialogElement>(null);
  function openPanel(title: string) {
    setPanel(title);
    setQuery("");
    dialog.current?.showModal();
    if (title === "全局搜索")
      requestAnimationFrame(() =>
        dialog.current?.querySelector("input")?.focus(),
      );
  }
  function appearance(value: string) {
    setTheme(value);
    localStorage.setItem("af.theme", value);
    applyTheme(value);
  }
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (
        (e.ctrlKey || e.metaKey) &&
        e.key.toLowerCase() === "k" &&
        !locked &&
        !document.querySelector('[role="alertdialog"]')
      ) {
        e.preventDefault();
        openPanel("全局搜索");
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [locked]);
  const notifications = overview?.notifications || [];
  const results =
    panel !== "全局搜索"
      ? []
      : [
          ...specs.map((s) => ({
            title: s.name,
            sub: "简报 · v" + s.version,
            tab: 0,
            id: s.id,
          })),
          ...runs.map((r) => ({
            title: specs.find((s) => s.id === r.spec_id)?.name || r.spec_id,
            sub:
              "运行 · " +
              (labels[r.state] || r.state) +
              " · " +
              r.id.slice(0, 8),
            tab: 1,
            id: r.id,
          })),
          ...approvals.map((a) => ({
            title: "审批 · " + a.recipient,
            sub:
              (labels[a.status] || a.status) + " · " + a.preview.slice(0, 80),
            tab: 2,
            id: a.id,
          })),
        ].filter((i) =>
          (i.title + i.sub).toLowerCase().includes(query.trim().toLowerCase()),
        );
  return (
    <div className="shell">
      <aside className="side" inert={locked}>
        <div className="wordmark">
          <span>
            <Layers />
          </span>
          AgentForge
        </div>
        <nav aria-label="主导航">
          {tabs.map(([i, title, Icon]) => (
            <a
              key={i}
              href={"#" + routes[i]}
              onClick={(e) => {
                if (!e.ctrlKey && !e.metaKey) {
                  e.preventDefault();
                  void go(i);
                }
              }}
              aria-current={
                tab === i || (tab === 0 && i === 6) ? "page" : undefined
              }
            >
              <Icon />
              {title}
              {i === 2 && count > 0 && <em>{count}</em>}
            </a>
          ))}
        </nav>
        <div className="manage">
          {admin && (
            <>
              <small>管理</small>
              <button
                onClick={() => go(4)}
                aria-current={tab === 4 ? "page" : undefined}
              >
                <Server />
                系统中心
              </button>
              <button
                onClick={() => go(3)}
                aria-current={tab === 3 ? "page" : undefined}
              >
                <Cpu />
                模型设置
              </button>
            </>
          )}
        </div>
        <div className="identity">
          <button onClick={() => openPanel("账户与外观")}>
            <span className="portrait">{initial}</span>
            <span>
              {user.role_label}
              <small>
                {user.username} · {online ? "本地演示" : "连接中"}
              </small>
            </span>
            <Settings2 />
          </button>
        </div>
      </aside>
      <dialog
        className="sheet"
        ref={dialog}
        aria-labelledby="sheet-title"
        onClose={() => {
          if (!dialog.current?.open) setPanel("");
        }}
      >
        <div className="between">
          <h2 id="sheet-title">{panel}</h2>
          <button
            className="round"
            aria-label="关闭面板"
            onClick={() => dialog.current?.close()}
          >
            <X />
          </button>
        </div>
        {panel === "账户与外观" && (
          <>
            <p>
              {user.role_label} · {user.username}
            </p>
            <label>
              外观
              <select
                value={theme}
                onChange={(e) => appearance(e.target.value)}
              >
                <option value="system">跟随系统</option>
                <option value="light">浅色</option>
                <option value="dark">深色</option>
              </select>
            </label>
            <label>
              文字大小
              <select
                defaultValue={document.documentElement.dataset.font}
                onChange={(e) => {
                  document.documentElement.dataset.font = e.target.value;
                  localStorage.setItem("af.font", e.target.value);
                }}
              >
                <option value="standard">标准</option>
                <option value="large">大号</option>
              </select>
            </label>
            {admin && (
              <>
                <button onClick={() => go(4)}>
                  <Server />
                  系统中心
                </button>
                <button onClick={() => go(3)}>
                  <Cpu />
                  模型设置
                </button>
              </>
            )}
            <button onClick={() => openPanel("全局搜索")}>
              <Search />
              全局搜索 · Ctrl+K
            </button>
            <button
              onClick={() => {
                dialog.current?.close();
                void act("刷新中", refresh);
              }}
            >
              <RefreshCw />
              刷新数据
            </button>
            <button className="danger" onClick={() => onLogout()}>
              <LogOut />
              退出登录
            </button>
          </>
        )}
        {panel === "全局搜索" && (
          <>
            <input
              autoFocus
              aria-label="全局搜索"
              type="text"
              placeholder="搜索简报、运行和审批…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            {results.slice(0, 60).map((r) => (
              <button key={r.id} onClick={() => go(r.tab, r.id)}>
                <span>
                  {r.title}
                  <small>{r.sub}</small>
                </span>
                <ChevronRight />
              </button>
            ))}
            {!results.length && <p>没有匹配的记录</p>}
          </>
        )}
        {panel === "通知中心" && (
          <>
            {!notifications.length && (
              <p>
                {overview ? "没有待处理通知" : "通知加载失败，请刷新数据。"}
              </p>
            )}
            {notifications.map((n) => (
              <button
                key={n.id}
                onClick={() =>
                  go(
                    n.approval_id ? 2 : n.run_id ? 1 : admin ? 4 : 5,
                    n.approval_id || n.run_id,
                  )
                }
              >
                <span>
                  {n.title}
                  <small>{n.message}</small>
                </span>
                <ChevronRight />
              </button>
            ))}
          </>
        )}
      </dialog>
      <main className="content">
        <div className="topline" inert={locked}>
          <div>
            {tab === 5 || tab === 6 ? (
              <>
                <h1>{tab === 5 ? "今天" : "我的简报"}</h1>
                <small>
                  {tab === 5
                    ? new Date(now).toLocaleDateString("zh-CN", {
                        month: "long",
                        day: "numeric",
                        weekday: "long",
                        timeZone: "Asia/Shanghai",
                      })
                    : specs.length + " 份简报"}
                </small>
              </>
            ) : (
              <button className="bare" onClick={() => go(tab === 0 ? 6 : 5)}>
                ‹ 返回{tab === 0 ? "我的简报" : "今天"}
              </button>
            )}
          </div>
          <div className="row">
            <button
              className="round desktop"
              aria-label="全局搜索"
              title="全局搜索 Ctrl+K"
              onClick={() => openPanel("全局搜索")}
            >
              <Search />
            </button>
            <button
              className="round desktop"
              aria-label="切换外观"
              onClick={() =>
                appearance(
                  document.documentElement.dataset.theme === "dark"
                    ? "light"
                    : "dark",
                )
              }
            >
              {document.documentElement.dataset.theme === "dark" ? (
                <Sun />
              ) : (
                <Moon />
              )}
            </button>
            <button
              className="round"
              aria-label="通知中心"
              onClick={() => openPanel("通知中心")}
            >
              <Bell />
              {notifications.length > 0 && <i />}
            </button>
            <button
              className="round mobile"
              aria-label="账户与外观"
              onClick={() => openPanel("账户与外观")}
            >
              {initial}
            </button>
            {canEdit && tab !== 0 && (
              <button
                className="primary create"
                aria-label="创建简报"
                onClick={() => go(0)}
              >
                <Plus />
                <span>创建简报</span>
              </button>
            )}
          </div>
        </div>
        <ActivityPanel />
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
            {!online && (
              <>
                <small>正在自动重连…</small>
                <button
                  onClick={() =>
                    act("刷新中", async () => {
                      await refresh();
                      window.dispatchEvent(new Event("af:reconnected"));
                    })
                  }
                >
                  重新连接
                </button>
              </>
            )}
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
          {ws &&
            (tab === 4 ||
              (tab === 0 && ws.budget.warning) ||
              (tab === 5 && (ws.budget.warning || ws.scheduler_error))) && (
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
                    hidden={!admin}
                    disabled={!online || locked || !admin}
                    onClick={() => void toggleSchedule()}
                  >
                    {ws.scheduled ? "暂停定时" : "启用定时"}
                  </button>
                </div>
              </div>
            )}
          {ws && (tab === 5 || tab === 6) && (
            <Home
              {...{
                specs,
                runs,
                pending,
                ws,
                overview,
                canEdit,
                canApprove,
                admin,
                go,
              }}
              library={tab === 6}
            />
          )}
          {ws && tab === 0 && (
            <Studio
              key={focus}
              {...{ specs, act, refresh, go, user, focus, canEdit, ws }}
            />
          )}
          {(tab === 1 || tab === 2) && (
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
          {tab === 4 && (
            <SystemCenter act={act} user={user} runs={runs} refresh={refresh} />
          )}
        </fieldset>
        {tab === 5 && ws && (
          <div className="status-strip">
            <span>
              {ws.scheduled ? "定时已启用" : "定时已暂停"} · 本月模拟费用 $
              {ws.budget.spent.toFixed(4)} / ${ws.budget.limit.toFixed(2)}
            </span>
            {admin && (
              <button
                className="bare"
                disabled={locked || !online}
                onClick={toggleSchedule}
              >
                {ws.scheduled ? "暂停定时" : "启用定时"}
              </button>
            )}
          </div>
        )}
        <footer>
          本机工作区 · 按简报选择联网或离线，投递为模拟。
          {ws?.persistent ? "记录保存在本机。" : "临时会话重启后清空。"}
          关闭浏览器后仍可运行定时任务。退出程序请使用系统托盘菜单。
        </footer>
      </main>
    </div>
  );
}

function AppContent() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [expired, setExpired] = useState(false);

  useEffect(() => {
    if (!getToken()) {
      setChecking(false);
      return;
    }
    api
      .me()
      .then((result) => setUser(result.user))
      .catch((e) => {
        if (e instanceof ApiError && e.code === 401) {
          clearToken();
          setExpired(true);
        }
      })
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
  if (!user)
    return (
      <>
        {expired && (
          <p className="reauth" role="status">
            服务已重新连接或会话已过期，请重新登录。已保存的简报仍在本机。
          </p>
        )}
        <Login
          onLogin={(u) => {
            setExpired(false);
            setUser(u);
          }}
        />
      </>
    );

  return (
    <Workspace
      user={user}
      onLogout={(expired = false) => {
        setExpired(expired);
        void api.logout().catch(() => undefined);
        if (!expired) history.replaceState(null, "", location.pathname);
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
