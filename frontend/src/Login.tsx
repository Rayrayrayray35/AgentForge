import { useEffect, useState } from "react";
import { AlertTriangle, ChevronRight, LogIn } from "lucide-react";
import { api, explain, setToken, type User } from "./api/client";
import { BrandMark } from "./ui";

const demos = [
  { username: "owner", password: "owner123", label: "普通用户" },
  { username: "approver", password: "approver123", label: "审批人员" },
  { username: "admin", password: "admin123", label: "系统管理员" },
];

export default function Login({ onLogin }: { onLogin: (user: User) => void }) {
  const [username, setUsername] = useState("owner");
  const [password, setPassword] = useState("owner123");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const [disconnected, mark] = useState(false);
  useEffect(() => {
    if (!disconnected) return;
    const timer = setInterval(async () => {
      try {
        const result = await fetch("/health", {
          cache: "no-store",
          signal: AbortSignal.timeout(2000),
        });
        if (result.ok) {
          mark(false);
          setError("");
        }
      } catch {
        /* Wait for a local tray restart. */
      }
    }, 3000);
    return () => clearInterval(timer);
  }, [disconnected]);
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await api.login(username, password);
      setToken(result.token);
      onLogin(result.user);
    } catch (e) {
      mark(e instanceof TypeError);
      setError(explain(e));
    } finally {
      setBusy(false);
    }
  }

  function fill(item: (typeof demos)[number]) {
    setUsername(item.username);
    setPassword(item.password);
    setError("");
  }

  return (
    <main className="login-page">
      <section className="card login-card">
        <div className="login-brand">
          <BrandMark size={30} />
          <div>
            <strong>AgentForge</strong>
            <small>本地智能体工作区</small>
          </div>
        </div>
        <h1>登录本地工作区</h1>
        <p className="muted">
          本地演示账号，按角色展示不同操作权限：普通用户创建与运行，审批人员审批，管理员管理配置与系统。
        </p>
        <form onSubmit={submit}>
          <label>
            用户名
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username"
            />
          </label>
          <label>
            密码
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
            />
          </label>
          {error && (
            <p className="notice" role="alert">
              <AlertTriangle />
              {error}
              {disconnected ? " 正在自动重连…" : ""}
            </p>
          )}
          <button
            className="primary login-submit"
            type="submit"
            disabled={busy}
          >
            <LogIn />
            {busy ? "登录中…" : "登录"}
          </button>
        </form>
        <div className="demo-accounts">
          <strong>演示账号</strong>
          <div className="demo-list">
            {demos.map((item) => (
              <button
                type="button"
                key={item.username}
                className="demo-row"
                onClick={() => fill(item)}
              >
                <span className="demo-meta">
                  <strong>{item.label}</strong>
                  <code>
                    {item.username} / {item.password}
                  </code>
                </span>
                <ChevronRight />
              </button>
            ))}
          </div>
        </div>
      </section>
    </main>
  );
}
