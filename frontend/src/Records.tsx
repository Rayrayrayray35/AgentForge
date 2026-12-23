import { useEffect, useState } from "react";
import {
  Inbox,
  Activity,
  ArrowRight,
  Check,
  X,
  FileText,
  GitCompareArrows,
  Route,
  ScrollText,
  RefreshCw,
} from "lucide-react";
import {
  api,
  explain,
  type Approval,
  type Run,
  type Trace,
  type Spec,
} from "./api/client";
import { labels, StateBadge, money, time, type Act } from "./shared";

interface Props {
  specs: Spec[];
  runs: Run[];
  approvals: Approval[];
  review: boolean;
  act: Act;
  focus: string;
  rev: number;
  now: number;
  online: boolean;
  refresh: () => Promise<void>;
  go: (tab: number, id?: string) => void;
}
function expiry(a: Approval, now: number) {
  if (a.status !== "pending") return a.status;
  if (a.used_at) return "used";
  if (!a.expires_at || !Number.isFinite(Date.parse(a.expires_at)))
    return "invalid";
  return Date.parse(a.expires_at) <= now ? "expired" : "pending";
}
function formatLine(s: string) {
  try {
    return JSON.stringify(JSON.parse(s), null, 2);
  } catch {
    return s;
  }
}
function policyText(reason: string) {
  return (
    reason
      ?.replace(
        /autonomy (L[01]) requires human approval/g,
        "$1 级别需要人工审批",
      )
      .replace(
        /L2 requires 3 clean runs \(currently (\d+)\)/g,
        "L2 需要 3 次无异常投递，当前已完成 $1 次",
      )
      .replace(
        "PII detected: human approval required",
        "检测到个人信息，已脱敏，需人工核对",
      )
      .replace(
        "degraded run: human approval required",
        "本次运行降级，需人工核对",
      )
      .replace(
        "L2 owner-only auto-delivery",
        "L2 已通过检查，仅向本人自动投递",
      ) || "未提供策略说明"
  );
}
function Preview({ text }: { text: string }) {
  return (
    <>
      <div className="preview">
        {text.split("\n").map((line, i) => {
          if (line.startsWith("# ")) return <h3 key={i}>{line.slice(2)}</h3>;
          if (line.startsWith("## "))
            return <strong key={i}>{line.slice(3)}</strong>;
          return <div key={i}>{line || " "}</div>;
        })}
      </div>
    </>
  );
}
function Diff({ diff }: { diff: Trace["diff"] }) {
  return (
    <div className="diff">
      <div className="row">
        <GitCompareArrows />
        快照差异{" "}
        {diff ? (
          <>
            <em>+{diff.added.length}</em>
            <em>−{diff.removed.length}</em>
            {!diff.changed && "没有变化"}
          </>
        ) : (
          "未生成"
        )}
      </div>
      {!diff ? (
        <p>本次没有可比较的快照。</p>
      ) : diff.changed ? (
        <div className="change">
          {diff.removed.map((s, i) => (
            <pre className="minus" key={i}>
              − {formatLine(s)}
            </pre>
          ))}
          {diff.added.map((s, i) => (
            <pre className="plus" key={i}>
              + {formatLine(s)}
            </pre>
          ))}
        </div>
      ) : (
        <p>本次快照与上次一致。</p>
      )}
    </div>
  );
}
function Timeline({ run: r, trace: t }: { run: Run; trace: Trace }) {
  return (
    <>
      <div className="stats">
        <div>
          执行步数<strong>{r.steps} / 8</strong>
        </div>
        <div>
          工具调用<strong>{r.tool_calls} / 6</strong>
        </div>
        <div>
          运行成本 (USD)<strong>{money(r.cost_usd)}</strong>
        </div>
      </div>
      <h2>
        <Route />
        运行时间线
      </h2>
      <ol>
        <li>
          计划时间<span>{time(r.scheduled_at)}</span>
        </li>
        {r.started_at && (
          <li>
            开始执行<span>{time(r.started_at)}</span>
          </li>
        )}
        {t.tool_calls
          .filter((c) => c.tool !== "send_digest")
          .map((c, i) => (
            <li key={i}>
              <code>{c.tool}</code>
              <span>
                {c.latency_ms} ms · {money(c.cost_usd)} ·{" "}
                {labels[c.status] || c.status}
              </span>
            </li>
          ))}
        {t.policy && (
          <li>
            策略{t.policy.allowed ? "通过" : "拦截"}
            <span>{policyText(t.policy.reason)}</span>
          </li>
        )}
        {t.tool_calls
          .filter((c) => c.tool === "send_digest")
          .map((c, i) => (
            <li key={i}>
              <code>{c.tool}</code>
              <span>
                {c.latency_ms} ms · {money(c.cost_usd)} ·{" "}
                {labels[c.status] || c.status}
              </span>
            </li>
          ))}
        <li>
          <StateBadge state={r.state} />
          <span>{r.finished_at && time(r.finished_at)}</span>
        </li>
      </ol>
      {t.delivery && (
        <p className="receipt">
          投递尝试 {t.delivery.attempts} 次 ·{" "}
          {t.delivery.receipt?.message_id
            ? "模拟回执 " + t.delivery.receipt.message_id
            : t.delivery.error || t.delivery.status}
        </p>
      )}
      <details>
        <summary>审计事件 ({t.audit?.length ?? 0})</summary>
        <ol>
          {t.audit?.map((e, i) => (
            <li key={i}>
              <code>{e.event}</code>
              <span>{time(e.at)}</span>
            </li>
          ))}
        </ol>
      </details>
      <details>
        <summary>
          <ScrollText />
          查看 Trace
        </summary>
        <pre className="change">{JSON.stringify(t, null, 2)}</pre>
      </details>
    </>
  );
}
export default function Records({
  specs,
  runs,
  approvals,
  review,
  act,
  refresh,
  go,
  focus,
  rev,
  now,
  online,
}: Props) {
  const [selected, select] = useState(focus),
    [filter, setFilter] = useState("all");
  const [data, setData] = useState<{
    key: string;
    trace?: Trace;
    error?: string;
  }>();
  const [view, setView] = useState<"preview" | "diff">("preview");
  const byId = new Map(runs.map((r) => [r.id, r]));
  const items = review
    ? approvals
        .map((a) => ({
          id: a.id,
          r: byId.get(a.run_id),
          a,
          state: expiry(a, now),
        }))
        .sort(
          (x, y) =>
            Number(y.state === "pending") - Number(x.state === "pending"),
        )
    : runs.map((r) => ({ id: r.id, r, a: undefined, state: r.state }));
  const visible = items.filter((i) => filter === "all" || i.state === filter);
  const active = visible.find((i) => i.id === selected) ?? visible[0];
  const r = active?.r,
    a = active?.a;
  const id = r?.id,
    key = id + "-" + rev;
  useEffect(() => {
    if (!id) return;
    let live = true;
    api
      .trace(id)
      .then((trace) => {
        if (live) setData({ key, trace });
      })
      .catch((e) => {
        if (live) setData({ key, error: explain(e) });
      });
    return () => {
      live = false;
    };
  }, [id, key]);
  const trace = data?.key === key ? data.trace : undefined;
  const title = (run?: Run) =>
    run
      ? (specs.find(
          (s) => s.id === run.spec_id && s.version === run.spec_version,
        )?.name || "简报 " + run.spec_id.slice(0, 8)) +
        " · v" +
        run.spec_version
      : "关联运行不存在";
  const canDecide =
    online &&
    a &&
    r &&
    active.state === "pending" &&
    r.state === "awaiting_approval" &&
    r.approval_id === a.id &&
    trace?.trace_id === r.trace_id &&
    trace.run_id === r.id &&
    trace.spec_id === r.spec_id &&
    trace.spec_version === r.spec_version &&
    trace.state === r.state &&
    trace.policy?.allowed &&
    trace.approval?.id === a.id &&
    !!a.content_hash &&
    trace.approval.content_hash === a.content_hash &&
    trace.approval.preview === a.preview &&
    trace.approval.recipient === a.recipient &&
    trace.approval.run_id === r.id &&
    trace.approval.status === "pending" &&
    trace.approval.expires_at === a.expires_at &&
    !!a.preview;
  function decide(choice: "approve" | "reject") {
    if (!a || !canDecide || expiry(a, Date.now()) !== "pending") return;
    if (
      !confirm(
        choice === "approve"
          ? "确认批准向 " + a.recipient + " 模拟投递这份简报？"
          : "确认拒绝这份简报？此操作不可撤销。",
      )
    )
      return;
    select(a.id);
    void act("提交审批", async () => {
      try {
        await api.decide(a.id, choice);
      } finally {
        await refresh();
      }
    });
  }
  return (
    <>
      <div className="title">
        <div>
          <h1>{review ? "审批队列" : "运行记录"}</h1>
          <p>
            {review
              ? "核对收件人、简报内容和快照差异，再决定是否批准。"
              : "查看每次运行锁定的版本、执行步骤与工具成本。"}
          </p>
        </div>
        <select
          className="pick"
          aria-label="按状态筛选"
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value);
            select("");
          }}
        >
          <option value="all">全部状态 ({items.length})</option>
          {[
            ...new Set([
              ...items.map((i) => i.state),
              ...(filter === "all" ? [] : [filter]),
            ]),
          ].map((s) => (
            <option key={s} value={s}>
              {labels[s] || s} ({items.filter((i) => i.state === s).length})
            </option>
          ))}
        </select>
      </div>
      {!active ? (
        <section className="card empty">
          {review ? <Inbox /> : <Activity />}
          <h2>
            {filter !== "all"
              ? "没有符合条件的记录"
              : review
                ? "暂无审批记录"
                : "还没有运行记录"}
          </h2>
          <p>
            {filter !== "all"
              ? "请切换状态筛选。"
              : "先在工作室中发布简报并运行。"}
          </p>
          <button onClick={() => (filter !== "all" ? setFilter("all") : go(0))}>
            {filter !== "all" ? "全部状态" : "前往工作室"}
            <ArrowRight />
          </button>
        </section>
      ) : (
        <div className="grid records">
          <section className="card list">
            <h2>
              {review ? <Inbox /> : <Activity />}
              {review ? "审批记录" : "运行历史"} <span>{visible.length}</span>
            </h2>
            {visible.map((i) => (
              <button
                className={active.id === i.id ? "chosen" : ""}
                key={i.id}
                onClick={() => {
                  select(i.id);
                  setView("preview");
                }}
              >
                <strong>{title(i.r)}</strong>
                <div className="spread">
                  <span>
                    {time(i.r?.started_at || i.r?.scheduled_at || null)}
                  </span>
                  <StateBadge state={i.state} />
                </div>
              </button>
            ))}
          </section>
          <section className="card detail">
            <div className="spread">
              <h2>{title(r)}</h2>
              <StateBadge state={active.state} />
            </div>
            {!r ? (
              <p className="notice">此审批记录已失效，无法核验关联运行。</p>
            ) : (
              <>
                <p className="trace">Trace ID · {r.trace_id}</p>
                {r.error && <p className="notice">{r.error}</p>}
                {data?.key !== key ? (
                  <p role="status">正在加载运行详情…</p>
                ) : !trace ? (
                  <div role="alert" className="notice">
                    {data.error}
                    <button onClick={() => act("刷新中", refresh)}>
                      <RefreshCw />
                      重试
                    </button>
                  </div>
                ) : a ? (
                  <>
                    <div className="meta">
                      收件人 <strong>{a.recipient}</strong> · 截止{" "}
                      {time(a.expires_at)}
                      <p>运行状态 · {labels[r.state] || r.state}</p>
                      <p>{policyText(a.policy_reason)}</p>
                      <code title={a.content_hash}>
                        内容指纹 · {a.content_hash?.slice(0, 16)}
                      </code>
                    </div>
                    <div className="row subnav">
                      <button
                        aria-pressed={view === "preview"}
                        onClick={() => setView("preview")}
                      >
                        <FileText />
                        简报预览
                      </button>
                      <button
                        aria-pressed={view === "diff"}
                        onClick={() => setView("diff")}
                      >
                        <GitCompareArrows />
                        快照对比
                      </button>
                    </div>
                    {view === "preview" ? (
                      <Preview text={a.preview || "暂无预览"} />
                    ) : (
                      <Diff diff={trace.diff} />
                    )}
                    {active.state === "pending" && !canDecide && (
                      <p className="notice">
                        审批与运行记录不匹配或已失效，无法操作。请刷新数据。
                      </p>
                    )}
                    <div className="actions row">
                      <button onClick={() => go(1, r.id)}>
                        运行详情
                        <ArrowRight />
                      </button>
                      {active.state === "pending" ? (
                        <>
                          <button
                            disabled={!canDecide}
                            className="reject"
                            onClick={() => decide("reject")}
                          >
                            <X />
                            拒绝
                          </button>
                          <button
                            disabled={!canDecide}
                            className="primary"
                            onClick={() => decide("approve")}
                          >
                            <Check />
                            批准投递
                          </button>
                        </>
                      ) : (
                        <>
                          运行状态 <StateBadge state={r.state} />
                        </>
                      )}
                    </div>
                  </>
                ) : (
                  <>
                    <Timeline run={r} trace={trace} />
                    {r.approval_id && (
                      <div className="actions row">
                        <button
                          className="primary"
                          onClick={() => go(2, r.approval_id!)}
                        >
                          {r.state === "awaiting_approval"
                            ? "前往审批"
                            : "查看审批"}
                          <ArrowRight />
                        </button>
                      </div>
                    )}
                  </>
                )}
              </>
            )}
          </section>
        </div>
      )}
    </>
  );
}
