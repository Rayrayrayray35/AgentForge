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
  Search,
  ChevronRight,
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
import { CopyButton, Segmented, Skeleton, useConfirm, useToast } from "./ui";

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
  canApprove: boolean;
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
    <div className="preview">
      {text.split("\n").map((line, i) => {
        if (line.startsWith("# ")) return <h3 key={i}>{line.slice(2)}</h3>;
        if (line.startsWith("## "))
          return <strong key={i}>{line.slice(3)}</strong>;
        if (line.startsWith("- ") || line.startsWith("* "))
          return (
            <div className="preview-item" key={i}>
              • {line.slice(2)}
            </div>
          );
        return <div key={i}>{line || "\u00A0"}</div>;
      })}
    </div>
  );
}
function Diff({ diff }: { diff: Trace["diff"] }) {
  return (
    <div className="diff">
      <div className="diff-head">
        <div className="diff-title">
          <GitCompareArrows />
          快照差异
        </div>
        <div className="diff-summary">
          {diff ? (
            <>
              <em className="plus-count">+{diff.added.length}</em>
              <em className="minus-count">−{diff.removed.length}</em>
              {!diff.changed && <span className="muted">没有变化</span>}
            </>
          ) : (
            <span className="muted">未生成</span>
          )}
        </div>
      </div>
      {!diff ? (
        <p className="muted">本次没有可比较的快照。</p>
      ) : diff.changed ? (
        <div className="change">
          {diff.removed.map((s, i) => (
            <div className="diff-line minus" key={i}>
              <span className="diff-sign">−</span>
              <pre>{formatLine(s)}</pre>
            </div>
          ))}
          {diff.added.map((s, i) => (
            <div className="diff-line plus" key={i}>
              <span className="diff-sign">+</span>
              <pre>{formatLine(s)}</pre>
            </div>
          ))}
        </div>
      ) : (
        <p className="muted">本次快照与上次一致。</p>
      )}
    </div>
  );
}
function Timeline({ run: r, trace: t }: { run: Run; trace: Trace }) {
  const json = JSON.stringify(t, null, 2);
  return (
    <>
      <div className="stats">
        <div>
          <small>执行步数</small>
          <strong>{r.steps} / 8</strong>
        </div>
        <div>
          <small>工具调用</small>
          <strong>{r.tool_calls} / 6</strong>
        </div>
        <div>
          <small>运行成本 (USD)</small>
          <strong>{money(r.cost_usd)}</strong>
        </div>
      </div>
      <h2>
        <Route />
        运行时间线
      </h2>
      <ol className="timeline">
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
        <ol className="timeline">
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
        <div className="trace-json-wrap">
          <div className="trace-json-head">
            <span>trace.json</span>
            <CopyButton value={json} label="复制 Trace" compact />
          </div>
          <pre className="trace-json">{json}</pre>
        </div>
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
  canApprove,
}: Props) {
  const confirm = useConfirm();
  const toast = useToast();
  const [selected, select] = useState(focus),
    [filter, setFilter] = useState("all"),
    [query, setQuery] = useState(""),
    [day, setDay] = useState("");
  const [data, setData] = useState<{
    key: string;
    trace?: Trace;
    error?: string;
  }>();
  const [view, setView] = useState<"preview" | "diff">("preview");
  const byId = new Map(runs.map((r) => [r.id, r]));
  const title = (run?: Run) =>
    run
      ? (specs.find(
          (s) => s.id === run.spec_id && s.version === run.spec_version,
        )?.name ||
          specs.find((s) => s.id === run.spec_id)?.name ||
          "简报 " + run.spec_id.slice(0, 8)) +
        " · v" +
        run.spec_version
      : "关联运行不存在";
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
  const needle = query.trim().toLowerCase();
  const filtered = filter !== "all" || !!needle || !!day;
  const visible = items.filter((i) => {
    if (filter !== "all" && i.state !== filter) return false;
    if (day) {
      const start = i.r?.started_at || i.r?.scheduled_at;
      if (
        !start ||
        new Date(start).toLocaleDateString("sv-SE", {
          timeZone: "Asia/Shanghai",
        }) !== day
      )
        return false;
    }
    if (!needle) return true;
    const r = i.r;
    const a = i.a;
    const haystack = [
      title(r),
      r?.id,
      r?.trace_id,
      r?.error,
      a?.recipient,
      a?.preview,
      a?.content_hash,
      a?.policy_reason,
      labels[i.state],
      i.state,
    ]
      .filter(Boolean)
      .join("\n")
      .toLowerCase();
    return haystack.includes(needle);
  });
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
  async function decide(choice: "approve" | "reject") {
    const approval = a;
    if (
      !approval ||
      !canApprove ||
      !canDecide ||
      expiry(approval, Date.now()) !== "pending"
    )
      return;
    const ok = await confirm(
      choice === "approve"
        ? {
            title: "批准并投递？",
            message: "确认批准向 " + approval.recipient + " 模拟投递这份简报？",
            confirmLabel: "批准投递",
            tone: "primary",
          }
        : {
            title: "拒绝这份简报？",
            message: "拒绝后此操作不可撤销。",
            confirmLabel: "确认拒绝",
            tone: "danger",
          },
    );
    if (!ok) return;
    if (expiry(approval, Date.now()) !== "pending") {
      await act("刷新中", refresh);
      return;
    }
    select(approval.id);
    await act("提交审批", async () => {
      try {
        await api.decide(approval.id, choice);
      } finally {
        await refresh();
      }
      toast(
        choice === "approve" ? "审批已提交，请核对投递结果" : "已拒绝简报",
        "success",
      );
    });
  }
  const statuses = [
    ...new Set([
      ...items.map((i) => i.state),
      ...(filter === "all" ? [] : [filter]),
    ]),
  ];
  const filterOptions = [
    { value: "all", label: "全部", count: items.length },
    ...statuses.map((s) => ({
      value: s,
      label: labels[s] || s,
      count: items.filter((i) => i.state === s).length,
    })),
  ];
  const clearFilters = () => {
    setDay("");
    setFilter("all");
    setQuery("");
    select("");
  };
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
        <div className="title-actions">
          <span className="count-badge">
            {visible.length === items.length
              ? `${items.length} 条`
              : `${visible.length} / ${items.length} 条`}
          </span>
        </div>
      </div>
      {items.length > 0 && (
        <div className="records-toolbar">
          <label className="date-filter">
            北京日期
            <input
              type="date"
              value={day}
              onChange={(e) => setDay(e.target.value)}
            />
          </label>
          <div className="search-field">
            <Search />
            <input
              type="search"
              aria-label="搜索记录"
              placeholder={
                review ? "搜索收件人、内容或状态" : "搜索简报、Trace 或状态"
              }
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                select("");
              }}
            />
            {query && (
              <button
                type="button"
                className="search-clear"
                aria-label="清除搜索"
                onClick={() => {
                  setQuery("");
                  select("");
                }}
              >
                <X />
              </button>
            )}
          </div>
          <Segmented
            value={filter}
            options={filterOptions}
            onChange={(value) => {
              setFilter(value);
              select("");
            }}
            ariaLabel="按状态筛选"
          />
        </div>
      )}
      {!active ? (
        <section className="card empty">
          {review ? <Inbox /> : <Activity />}
          <h2>
            {filtered
              ? "没有符合条件的记录"
              : review
                ? "暂无审批记录"
                : "还没有运行记录"}
          </h2>
          <p>
            {filtered
              ? "请调整搜索关键词或状态筛选。"
              : "先在工作室中发布简报并运行。"}
          </p>
          <button
            onClick={() => {
              if (filtered) clearFilters();
              else go(6);
            }}
          >
            {filtered ? "清除筛选" : "我的简报"}
            <ArrowRight />
          </button>
        </section>
      ) : (
        <div className="grid records">
          <section className="card list">
            <div className="list-head">
              <h2>
                {review ? <Inbox /> : <Activity />}
                {review ? "审批记录" : "运行历史"}
                <span className="count-badge">{visible.length}</span>
              </h2>
            </div>
            <div className="list-rows">
              {visible.map((i) => (
                <button
                  className={"list-row" + (active.id === i.id ? " chosen" : "")}
                  key={i.id}
                  onClick={() => {
                    select(i.id);
                    if (matchMedia("(max-width:760px)").matches)
                      requestAnimationFrame(() =>
                        document
                          .querySelector(".records .detail")
                          ?.scrollIntoView({ block: "start" }),
                      );
                    setView("preview");
                  }}
                >
                  <span className="row-icon">
                    {review ? <Inbox /> : <Activity />}
                  </span>
                  <span className="row-main">
                    <strong>{title(i.r)}</strong>
                    <span className="row-sub">
                      {time(i.r?.started_at || i.r?.scheduled_at || null)}
                    </span>
                  </span>
                  <span className="row-trailing">
                    <StateBadge state={i.state} />
                    <ChevronRight className="chevron" />
                  </span>
                </button>
              ))}
            </div>
          </section>
          <section className="card detail">
            <div className="detail-head">
              <div>
                <span className="eyebrow">
                  {review ? "审批详情" : "运行详情"}
                </span>
                <h2>{title(r)}</h2>
              </div>
              <StateBadge state={active.state} />
            </div>
            {!r ? (
              <p className="notice">此审批记录已失效，无法核验关联运行。</p>
            ) : (
              <>
                <div className="trace-line">
                  <span className="eyebrow">Trace ID</span>
                  <code>{r.trace_id}</code>
                  <CopyButton
                    value={r.trace_id}
                    compact
                    title="复制 Trace ID"
                  />
                </div>
                {r.error && (
                  <p className="notice">
                    {r.state === "rejected"
                      ? "本期已被拒绝，不会投递。"
                      : r.state === "expired"
                        ? "审批已过期，需要重新运行。"
                        : r.state === "cancelled"
                          ? "本次运行已取消。"
                          : r.error}
                  </p>
                )}
                {data?.key !== key ? (
                  <Skeleton lines={5} />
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
                      <div className="meta-row">
                        <span>收件人</span>
                        <strong>{a.recipient}</strong>
                      </div>
                      <div className="meta-row">
                        <span>截止时间</span>
                        <span>
                          {time(a.expires_at)}
                          {a.expires_at &&
                            active.state === "pending" &&
                            " · 剩余 " +
                              Math.max(
                                1,
                                Math.ceil(
                                  (Date.parse(a.expires_at) - now) / 60000,
                                ),
                              ) +
                              " 分钟"}
                        </span>
                      </div>
                      <div className="meta-row">
                        <span>运行状态</span>
                        <span>{labels[r.state] || r.state}</span>
                      </div>
                      <div className="meta-row">
                        <span>策略说明</span>
                        <span>{policyText(a.policy_reason)}</span>
                      </div>
                      <div className="meta-row">
                        <span>内容指纹</span>
                        <span className="copy-line">
                          <code title={a.content_hash}>
                            {a.content_hash?.slice(0, 16)}
                          </code>
                          {a.content_hash && (
                            <CopyButton
                              value={a.content_hash}
                              compact
                              title="复制完整内容指纹"
                            />
                          )}
                        </span>
                      </div>
                    </div>
                    <Segmented
                      className="view-switch"
                      ariaLabel="审批详情视图"
                      value={view}
                      onChange={setView}
                      options={[
                        {
                          value: "preview",
                          label: "简报预览",
                          icon: <FileText />,
                        },
                        {
                          value: "diff",
                          label: "快照对比",
                          icon: <GitCompareArrows />,
                        },
                      ]}
                    />
                    {view === "preview" ? (
                      <div className="preview-panel">
                        <div className="panel-head">
                          <strong>简报预览</strong>
                          {a.preview && (
                            <CopyButton
                              value={a.preview}
                              label="复制预览"
                              compact
                            />
                          )}
                        </div>
                        <Preview text={a.preview || "暂无预览"} />
                      </div>
                    ) : (
                      <Diff diff={trace.diff} />
                    )}
                    {active.state === "pending" && !canApprove && (
                      <p className="notice">
                        当前账号没有审批权限，请切换到审批人员或管理员账号处理。
                      </p>
                    )}
                    {active.state === "pending" && canApprove && !canDecide && (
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
                            disabled={!canApprove || !canDecide}
                            className="reject"
                            onClick={() => void decide("reject")}
                          >
                            <X />
                            拒绝
                          </button>
                          <button
                            disabled={!canApprove || !canDecide}
                            className="primary"
                            onClick={() => void decide("approve")}
                          >
                            <Check />
                            批准投递
                          </button>
                        </>
                      ) : (
                        <span className="action-state">
                          运行状态 <StateBadge state={r.state} />
                        </span>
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
