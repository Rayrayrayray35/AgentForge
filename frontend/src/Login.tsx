import { useState } from "react";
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

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await api.login(username, password);
      setToken(result.token);
      onLogin(result.user);
    } catch (e) {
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
      <div className="login-shell">
        <aside className="login-story">
          <div className="login-story-brand">
            <BrandMark size={34} />
            <div>
              <strong>AgentForge</strong>
              <small>Studio · Local</small>
            </div>
          </div>
          <div className="login-story-copy">
            <p className="login-kicker">受控简报工作区</p>
            <h1>
              让每一条简报，
              <br />
              都留下可查的来路。
            </h1>
            <p>
              把需求整理成版本化的 Spec，在封闭工具与预算内运行，并把每条外发内容交给审批。
            </p>
          </div>
          <ol className="login-steps">
            <li>
              <span>01</span>
              <div>
                <strong>写需求</strong>
                <small>自然语言生成结构草稿</small>
              </div>
            </li>
            <li>
              <span>02</span>
              <div>
                <strong>校验计划</strong>
                <small>工具、范围与预算逐项检查</small>
              </div>
            </li>
            <li>
              <span>03</span>
              <div>
                <strong>运行留痕</strong>
                <small>每次调用都有记录与上限</small>
              </div>
            </li>
            <li>
              <span>04</span>
              <div>
                <strong>审批投递</strong>
                <small>外发内容绑定版本与收件人</small>
              </div>
            </li>
          </ol>
          <p className="login-story-foot">本地演示 · 数据保存在本机</p>
        </aside>
        <section className="login-card">
          <p className="login-kicker">本地工作区</p>
          <h1>登录</h1>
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
              </p>
            )}
            <button className="primary login-submit" type="submit" disabled={busy}>
              <LogIn />
              {busy ? "登录中…" : "进入工作区"}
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
      </div>
    </main>
  );
}