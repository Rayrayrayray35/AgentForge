import { useEffect, useState } from "react";
import {
  ArrowRight,
  CalendarClock,
  ChevronRight,
  Clock3,
  GraduationCap,
  Landmark,
  Newspaper,
  Plus,
  Radar,
  Sparkles,
} from "lucide-react";
import {
  api,
  type Spec,
  type Approval,
  type Run,
  type Workspace,
  type SystemOverview,
} from "./api/client";
import { StateBadge, labels } from "./shared";
import { summary, dateLabel } from "./Schedule";
import landscape from "./landscape.svg?no-inline";

type Props = {
  specs: Spec[];
  runs: Run[];
  pending: Approval[];
  ws: Workspace;
  overview?: SystemOverview;
  canEdit: boolean;
  canApprove: boolean;
  admin: boolean;
  library: boolean;
  go: (index: number, id?: string) => Promise<void>;
};
function SymbolTile({ name }: { name: string }) {
  const [Icon, color] = /论文|科研/.test(name)
    ? ([GraduationCap, "#9b45bc"] as const)
    : /政策|报告/.test(name)
      ? ([Landmark, "#ae5815"] as const)
      : /竞品|追踪/.test(name)
        ? ([Radar, "#047e95"] as const)
        : /AI|智能/i.test(name)
          ? ([Sparkles, "#5357da"] as const)
          : ([Newspaper, "#335ecd"] as const);
  return (
    <span className="symbol-tile" style={{ background: color + "18", color }}>
      <Icon />
    </span>
  );
}
function Agenda({ specs, ws }: { specs: Spec[]; ws: Workspace }) {
  const [list, setList] = useState<{ id: string; at: string }[]>([]);
  const [warning, setWarning] = useState(false);
  const schedules = JSON.stringify(
    specs
      .filter((s) => s.status === "published")
      .map((s) => [s.id, s.schedule]),
  );
  useEffect(() => {
    let active = true;
    const plans: [string, string][] = JSON.parse(schedules);
    async function update() {
      const unique = Array.from(new Set(plans.map((p) => p[1])));
      const results = await Promise.allSettled(
        unique.map((cron) => api.schedulePreview(cron)),
      );
      if (!active) return;
      setWarning(results.some((r) => r.status === "rejected"));
      setList(
        plans
          .flatMap(([id, cron]) => {
            const result = results[unique.indexOf(cron)];
            return result.status === "fulfilled"
              ? result.value.times.map((at) => ({ id, at }))
              : [];
          })
          .sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
          .slice(0, 3),
      );
    }
    void update();
    const interval = setInterval(update, 60000);
    return () => {
      active = false;
      clearInterval(interval);
    };
  }, [schedules]);
  return (
    <section className="paper agenda">
      <div className="between">
        <h2>{ws.scheduled && !ws.scheduler_error ? "接下来" : "计划预览"}</h2>
        <small>北京时间</small>
      </div>
      {!ws.scheduled && <small>定时已暂停 · 仅供预览</small>}
      {ws.scheduler_error && <small>调度异常，请检查系统中心</small>}
      {warning && <small>部分计划暂时无法计算</small>}
      {list.length ? (
        list.map(({ at, id }) => (
          <div className="event" key={at + id}>
            <time>
              {new Date(at).toLocaleTimeString("zh-CN", {
                timeZone: "Asia/Shanghai",
                hour: "2-digit",
                minute: "2-digit",
                hourCycle: "h23",
              })}
            </time>
            <div>
              <b>{specs.find((s) => s.id === id)?.name}</b>
              <small>{dateLabel(at).split(/\s/)[0]}</small>
            </div>
          </div>
        ))
      ) : (
        <p className="empty-note">
          <CalendarClock />
          {schedules === "[]"
            ? "发布后可在这里核对未来三次计划。"
            : "暂无可显示的时间"}
        </p>
      )}
    </section>
  );
}
export default function Home({
  specs,
  runs,
  pending,
  ws,
  overview,
  canEdit,
  canApprove,
  admin,
  library,
  go,
}: Props) {
  const [needle, search] = useState(""),
    [filter, setFilter] = useState("all");
  const shown = specs.filter(
    (s) =>
      [s.name, s.prompt, s.owner_id]
        .join(" ")
        .toLowerCase()
        .includes(needle.trim().toLowerCase()) &&
      (filter === "all" || s.status === filter),
  );
  const a = pending[0],
    run = runs.find((r) => r.id === a?.run_id),
    item = specs.find((s) => s.id === run?.spec_id);
  const draft = specs.find(
    (s) => s.status === "draft" || s.status === "validated",
  );
  const issue =
    admin &&
    (ws.scheduler_error ||
      overview?.database.status === "error" ||
      overview?.scheduler.missed);
  let primary = {
    tag: "从模板开始",
    name: "创建第一份简报",
    body: "选择主题和时间，预览结果后再发布。",
    action: "创建简报",
    open: () => go(0),
  };
  if (specs.length || !canEdit)
    primary = {
      tag: "今天的工作",
      name: "暂无待审批简报",
      body: specs.length
        ? "已发布 " +
          specs.filter((s) => s.status === "published").length +
          " 份简报，可随时查看执行结果。"
        : "发布并运行简报后，待审批内容会出现在这里。",
      action: "查看运行记录",
      open: () => go(1),
    };
  if (canEdit && draft)
    primary = {
      tag: "继续编辑",
      name: draft.name,
      body: "第 " + draft.version + " 版 · " + labels[draft.status],
      action: "继续创建",
      open: () => go(0, draft.id),
    };
  if (a && run)
    primary = {
      tag:
        "待审批 · " +
        (a.expires_at
          ? dateLabel(a.expires_at) + " 截止（北京）"
          : "请及时处理"),
      name: item?.name || "简报待审批",
      body: "第 " + run.spec_version + " 版 · 模拟收件人 " + a.recipient,
      action: canApprove ? "查看并审批" : "查看进度",
      open: () => go(2, a.id),
    };
  if (issue)
    primary = {
      tag: "需要处理",
      name: "工作区状态异常",
      body: "核对数据存储和调度心跳，避免错过简报。",
      action: "前往系统中心",
      open: () => go(4),
    };
  return (
    <>
      {!library ? (
        <>
          <div className="home-cols">
            <article
              className={"highlight" + (issue ? " fault" : "")}
              style={issue ? {} : { backgroundImage: "url(" + landscape + ")" }}
            >
              <strong>
                <Clock3 />
                {primary.tag}
              </strong>
              <h2>{primary.name}</h2>
              <p>{primary.body}</p>
              <button className="primary" onClick={primary.open}>
                {primary.action}
                <ArrowRight />
              </button>
            </article>
            <Agenda specs={specs} ws={ws} />
          </div>
          <div className="between section-head">
            <h2>我的简报</h2>
            <button className="bare" onClick={() => go(6)}>
              查看全部 <ChevronRight />
            </button>
          </div>
        </>
      ) : (
        <div className="search-bar">
          <input
            aria-label="搜索简报"
            type="search"
            value={needle}
            placeholder="搜索名称、需求或负责人…"
            onChange={(e) => search(e.target.value)}
          />
          <select
            aria-label="筛选简报"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          >
            <option value="all">全部状态</option>
            {["draft", "validated", "published", "archived"].map((s) => (
              <option key={s} value={s}>
                {labels[s]}
              </option>
            ))}
          </select>
        </div>
      )}
      <div className="paper">
        {(library ? shown : specs.slice(0, 4)).map((s) => {
          const approval = pending.find((p) =>
            runs.some((r) => r.spec_id === s.id && r.id === p.run_id),
          );
          return (
            <button
              key={s.id}
              className="brief-entry"
              onClick={() => go(0, s.id)}
            >
              <SymbolTile name={s.name} />
              <span>
                <b>{s.name}</b>
                <small>
                  {s.news_mode === "online" ? "联网" : "离线"} ·{" "}
                  {summary(s.schedule)} · v{s.version} {labels[s.status]}
                </small>
              </span>
              {approval && <span className="badge amber">待审批</span>}
              <ChevronRight />
            </button>
          );
        })}
        {!(library ? shown : specs).length && (
          <div className="empty-note">
            {specs.length ? (
              "没有匹配的简报，请调整筛选。"
            ) : canEdit ? (
              <>
                <b>还没有简报</b>
                <span>试试 AI 行业日报、科研论文周报或自定义主题。</span>
                <button onClick={() => go(0)}>
                  <Plus />
                  从模板开始
                </button>
              </>
            ) : (
              "暂时没有可查看的简报"
            )}
          </div>
        )}
      </div>
    </>
  );
}
