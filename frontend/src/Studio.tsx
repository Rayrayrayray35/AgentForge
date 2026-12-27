import { useReducer, useState } from "react";
import {
  Globe,
  FileText,
  Rss,
  FileSearch,
  GitCompareArrows,
  Send,
  Sparkles,
  SlidersHorizontal,
  Blocks,
  ShieldCheck,
  Play,
  CheckCheck,
  Plus,
  Save,
  Upload,
  X,
} from "lucide-react";
import {
  api,
  ApiError,
  tools,
  type Tool,
  type Draft,
  type Spec,
} from "./api/client";
import { StateBadge, type Act } from "./shared";
import { CopyButton, useConfirm, useToast } from "./ui";

const catalogue: Record<
  Tool,
  { icon: typeof Globe; title: string; tone: string; desc: string }
> = {
  search_web: {
    icon: Globe,
    title: "网页搜索",
    tone: "#0a84ff",
    desc: "检索公开网页并提取摘要与来源",
  },
  fetch_page: {
    icon: FileText,
    title: "页面抓取",
    tone: "#5e5ce6",
    desc: "读取指定页面的正文内容",
  },
  read_feed: {
    icon: Rss,
    title: "订阅源读取",
    tone: "#ff9f0a",
    desc: "拉取 RSS / Atom 订阅的最新条目",
  },
  parse_document: {
    icon: FileSearch,
    title: "文档解析",
    tone: "#30b0c7",
    desc: "解析 PDF 等文档中的结构化信息",
  },
  diff_snapshot: {
    icon: GitCompareArrows,
    title: "快照对比",
    tone: "#af52de",
    desc: "与上次快照比较新增与删除的内容",
  },
  send_digest: {
    icon: Send,
    title: "简报投递",
    tone: "#5856d6",
    desc: "生成并投递最终简报（运行时必需）",
  },
};
const exampleNames = ["AI 行业日报", "技术博客追踪", "PDF 报告对比"];
const examples = [
  "每天早上汇总人工智能领域的三条重要动态，标明出处并生成中文简报。",
  "整理技术博客的 RSS 更新，按主题归类并标注变化。",
  "提取最新 PDF report 的关键数据，与上次快照对比。",
];
const blank: Draft = {
  name: "",
  prompt: "",
  owner_id: "owner",
  schedule: "0 8 * * *",
  autonomy_level: 1,
  tools: ["search_web", "fetch_page", "diff_snapshot", "send_digest"],
};
type Errors = Partial<Record<keyof Draft, string>>;
function cronValid(text: string) {
  const fields = text.trim().split(/\s+/);
  return (
    fields.length === 5 &&
    fields.every((field, i) =>
      field.split(",").every((item) => {
        const m = item.match(/^(\*|\d+)(?:-(\d+))?(?:\/(\d+))?$/);
        if (!m || Number(m[3] ?? 1) < 1) return false;
        if (m[1] === "*") return !m[2];
        return (
          +m[1] >= (i === 2 || i === 3 ? 1 : 0) &&
          +m[1] <= +(m[2] ?? m[1]) &&
          +(m[2] ?? m[1]) <= [59, 23, 31, 12, 7][i]
        );
      }),
    )
  );
}
function describeWeekday(field: string) {
  const names = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];
  if (/^\*\/\d+$/.test(field))
    return `每 ${field.split("/")[1]} 天`;
  const range = field.match(/^(\d)-(\d)$/);
  if (range) return `${names[+range[1]]}至${names[+range[2]]}`;
  return field
    .split(",")
    .map((item) => names[+item] ?? item)
    .join("、");
}
function describeCron(expr: string) {
  const text = expr.trim();
  if (!cronValid(text)) return "";
  const [minute, hour, day, month, weekday] = text.split(/\s+/);
  const pad = (value: string) => value.padStart(2, "0");
  let time: string;
  if (minute === "*" && hour === "*") time = "每分钟";
  else if (minute === "*") time = "每小时每分钟";
  else if (/^\*\/\d+$/.test(minute)) {
    const step = minute.split("/")[1];
    time =
      hour === "*"
        ? `每 ${step} 分钟`
        : `每天 ${pad(hour)} 点内每 ${step} 分钟`;
  } else if (hour === "*") time = `每小时第 ${minute} 分`;
  else if (/^\d+$/.test(minute) && /^\d+$/.test(hour))
    time = `${pad(hour)}:${pad(minute)}`;
  else time = `${hour}:${minute}`;

  const monthPrefix = month === "*" ? "" : `${month} 月`;
  let date: string;
  if (weekday !== "*") {
    date = describeWeekday(weekday);
    if (day !== "*") date = `${monthPrefix}${day} 日 ${date}`;
  } else if (day !== "*") {
    date = `${monthPrefix}${day} 日`;
  } else {
    date = month === "*" ? "每天" : `每年 ${monthPrefix}`;
  }
  if (date === "每天" && time.startsWith("每")) return `${time}（UTC）`;
  return `${date} ${time}（UTC）`;
}
function check(d: Draft) {
  const e: Errors = {};
  if (!d.prompt.trim()) e.prompt = "请输入简报需求";
  if (!d.name.trim()) e.name = "请输入简报名称";
  if (!d.owner_id.trim()) e.owner_id = "请输入所有者 ID";
  if (!cronValid(d.schedule))
    e.schedule = "请输入有效的五段 Cron，依次为分、时、日、月、星期";
  if (!d.tools.length) e.tools = "请至少选择一个工具";
  else if (!d.tools.includes("send_digest"))
    e.tools = "运行时需要选择简报投递工具";
  return e;
}
interface Props {
  specs: Spec[];
  act: Act;
  refresh: () => Promise<void>;
  go: (tab: number, id: string) => Promise<void>;
}
export default function Studio({ specs, act, refresh, go }: Props) {
  const confirm = useConfirm();
  const toast = useToast();
  const [, forceRender] = useReducer((v: number) => v + 1, 0);
  const [d, set] = useState<Draft>(blank),
    [base, setBase] = useState<Spec>(),
    [dirty, mark] = useState(false),
    [errors, show] = useState<Errors>({});
  const [preview, setPreview] = useState<string>();
  const [versions, setVersions] = useState<Spec[]>([]);
  const update = (patch: Partial<Draft>) => {
    setPreview(undefined);
    set({ ...d, ...patch });
    mark(true);
    show({});
  };
  function load(s?: Spec) {
    setPreview(undefined);
    setBase(s);
    set(
      s
        ? {
            name: s.name,
            prompt: s.prompt,
            tools: s.tools,
            owner_id: s.owner_id,
            schedule: s.schedule,
            autonomy_level: s.autonomy_level,
          }
        : blank,
    );
    mark(false);
    show({});
  }
  async function switchSpec(s?: Spec) {
    if (dirty) {
      const ok = await confirm({
        title: "放弃未保存的修改？",
        message: "当前草稿的修改尚未保存，切换后将丢失。",
        confirmLabel: "放弃修改",
        tone: "danger",
      });
      if (!ok) {
        forceRender();
        return;
      }
    }
    load(s);
    setVersions([]);
    if (s)
      void act("加载版本", async () =>
        setVersions((await api.versions(s.id)).reverse()),
      );
  }
  const changed = dirty || !base;
  const current = specs.find((s) => s.id === base?.id);
  const stale =
    !!base &&
    (!current ||
      current.version !== base.version ||
      current.status !== base.status);
  const status = changed ? "draft" : base.status;
  const field = (key: keyof Draft) =>
    errors[key] && <small role="alert">{errors[key]}</small>;
  function fail(messages: string[]) {
    const result: Errors = {};
    for (const msg of messages) {
      const key =
        (Object.keys(blank) as (keyof Draft)[]).find((k) => msg.includes(k)) ||
        (msg.includes("tool") ? "tools" : null);
      if (key) result[key] = msg;
    }
    show(result);
  }
  function generate() {
    if (!d.prompt.trim()) {
      show({ prompt: "请先描述需要生成的简报" });
      return;
    }
    void act("生成草稿", async () => {
      setPreview(undefined);
      set(await api.draft(d.prompt));
      mark(true);
      show({});
    });
  }
  async function save(validate: boolean) {
    const e = check(d);
    show(e);
    if (Object.keys(e).length) return;
    let s = base;
    try {
      if (s) {
        const latest = (await api.versions(s.id)).at(-1);
        if (latest?.version !== s.version || latest.status !== s.status) {
          await refresh();
          throw new Error("版本已更新，请从简报列表重新选择。");
        }
      }
      if (!s || dirty) {
        s = await api.save(d, s?.id, s?.version);
        load(s);
      }
      if (validate) {
        const result = await api.validate(s.id, s.version);
        if (!result.valid) {
          show(result.field_errors);
          throw new Error("校验失败 · " + result.errors.join("，"));
        }
        load({ ...s, status: "validated" });
      }
      toast(validate ? "简报已通过校验" : "草稿已保存", "success");
    } catch (e) {
      if (e instanceof ApiError) fail(e.fields);
      throw e;
    } finally {
      await refresh();
      if (s) setVersions((await api.versions(s.id)).reverse());
    }
  }
  async function publish(s: Spec) {
    const ok = await confirm({
      title: "发布 v" + s.version + "？",
      message: "发布后该版本将锁定，可用于定时运行或立即运行。",
      confirmLabel: "发布版本",
      tone: "primary",
    });
    if (!ok) return;
    await act("发布版本", async () => {
      const latest = (await api.versions(s.id)).at(-1);
      if (latest?.version !== s.version || latest.status !== "validated") {
        await refresh();
        throw new Error("版本已更新，请重新选择。");
      }
      load(await api.publish(s));
      await refresh();
      toast("已发布「" + s.name + "」v" + s.version, "success");
    });
  }
  async function run(s: Spec) {
    if (s.autonomy_level === 2) {
      const ok = await confirm({
        title: "确认运行 L2 简报？",
        message: "L2 前三次需人工审批，之后可能自动模拟投递给本人。",
        confirmLabel: "立即运行",
        tone: "primary",
      });
      if (!ok) return;
    }
    await act("运行简报", async () => {
      const r = await api.run(s);
      toast("已创建运行任务", "success");
      await go(1, r.id);
    });
  }
  async function archive(s: Spec) {
    const ok = await confirm({
      title: "归档这份简报？",
      message:
        "归档会停止这份简报的调度并取消其所有待审批运行，历史记录会保留。",
      confirmLabel: "确认归档",
      tone: "danger",
    });
    if (!ok) return;
    await act("归档中", async () => {
      load(await api.archive(s));
      await refresh();
      toast("简报已归档", "success");
    });
  }
  const previous = dirty
    ? base
    : versions.find((v) => v.version === (base?.version || 0) - 1);
  const names: Record<keyof Draft, string> = {
    prompt: "需求",
    name: "名称",
    schedule: "时间",
    tools: "工具",
    owner_id: "所有者",
    autonomy_level: "自主级别",
  };
  const edits = previous
    ? (Object.keys(names) as (keyof Draft)[]).filter(
        (k) => String(previous[k]) !== String(d[k]),
      )
    : [];
  function toggle(t: Tool) {
    update({
      tools: d.tools.includes(t)
        ? d.tools.filter((x) => x !== t)
        : [...d.tools, t],
    });
  }
  const cronHint = describeCron(d.schedule);
  return (
    <>
      <div className="title">
        <div>
          <h1>简报工作室</h1>
          <p>用自然语言描述需求，配置并发布你的简报智能体。</p>
        </div>
        <div className="row title-actions">
          <select
            className="pick"
            aria-label="选择简报"
            value={base?.id || ""}
            onChange={(e) =>
              void switchSpec(specs.find((s) => s.id === e.target.value))
            }
          >
            <option value="">我的简报 ({specs.length})</option>
            {specs.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} · v{s.version}
                {s.status === "archived" ? " · 已归档" : ""}
              </option>
            ))}
          </select>
          <button onClick={() => void switchSpec()}>
            <Plus />
            新建
          </button>
        </div>
      </div>
      {stale && (
        <p className="notice warning">
          当前为历史版本或记录已更新，请重新打开最新版本后操作。
          <button onClick={() => void switchSpec(current)}>打开最新版本</button>
        </p>
      )}
      <div className="studio grid">
        <div className="stack">
          <section className="card composer">
            <div className="spread">
              <h2>
                <Sparkles />
                描述需求
              </h2>
            </div>
            <div className="examples-row">
              <span className="examples-label">使用示例</span>
              {exampleNames.map((name, i) => (
                <button
                  key={name}
                  type="button"
                  className="chip"
                  onClick={() => update({ prompt: examples[i] })}
                >
                  {name}
                </button>
              ))}
            </div>
            <div className="inputbox">
              <textarea
                aria-label="简报需求"
                placeholder={
                  "例如，每天早上汇总人工智能领域的三条重要动态，标明出处并生成中文简报。"
                }
                maxLength={500}
                value={d.prompt}
                onChange={(e) => update({ prompt: e.target.value })}
              />
              <div className="spread">
                <span className="muted">{d.prompt.length} / 500</span>
                <button
                  className="primary"
                  title="根据需求重新生成下方配置"
                  onClick={generate}
                >
                  <Sparkles />
                  生成草稿
                </button>
              </div>
            </div>
            {field("prompt")}
          </section>
          <section className="card form">
            <div className="spread">
              <h2>
                <SlidersHorizontal />
                简报配置
              </h2>
              <div className="row">
                {base && (
                  <select
                    className="mini"
                    aria-label="历史版本"
                    value={base.version}
                    onChange={(e) =>
                      void switchSpec(
                        versions.find(
                          (s) => s.version === Number(e.target.value),
                        ),
                      )
                    }
                  >
                    {(versions.length ? versions : [base]).map((v) => (
                      <option key={v.version} value={v.version}>
                        v{v.version}
                      </option>
                    ))}
                  </select>
                )}
                <StateBadge state={status} />
              </div>
            </div>
            <div className="fields">
              <label>
                简报名称
                <input
                  maxLength={120}
                  placeholder="为这份简报命名"
                  value={d.name}
                  onChange={(e) => update({ name: e.target.value })}
                />
                {field("name")}
              </label>
              <label>
                执行计划 <span>· Cron (UTC)</span>
                <input
                  placeholder="0 8 * * *"
                  value={d.schedule}
                  onChange={(e) => update({ schedule: e.target.value })}
                />
                {field("schedule") || (
                  <small className="field-hint">
                    {cronHint || "五段格式：分 时 日 月 星期，例如 0 8 * * *"}
                  </small>
                )}
              </label>
              <label>
                所有者 ID
                <input
                  value={d.owner_id}
                  onChange={(e) => update({ owner_id: e.target.value })}
                />
                {field("owner_id")}
              </label>
              <label>
                自主级别
                <select
                  value={d.autonomy_level}
                  onChange={(e) => update({ autonomy_level: +e.target.value })}
                >
                  <option value="0">L0 · 全部人工审批</option>
                  <option value="1">L1 · 投递前审批</option>
                  <option value="2">L2 · 允许自动投递给本人</option>
                </select>
                <small className="field-hint">
                  {d.autonomy_level === 0
                    ? "每次运行与投递都需要人工审批。"
                    : d.autonomy_level === 1
                      ? "生成简报后、投递前需要人工审批。"
                      : "完成 3 次无异常投递后，仅允许向本人自动投递。"}
                </small>
              </label>
            </div>
            {previous && edits.length > 0 && (
              <details className="versions">
                <summary>
                  与 v{previous.version} 相比 · {edits.length} 项变更
                </summary>
                {edits.map((k) => (
                  <div key={k}>
                    <strong>{names[k]}</strong>
                    <del>{String(previous[k])}</del>
                    <ins>{String(d[k])}</ins>
                  </div>
                ))}
              </details>
            )}
            {base && !dirty && status !== "archived" && (
              <div className="estimate">
                <span>
                  每次预计{" "}
                  <strong>${base.estimated_cost_usd.toFixed(4)}</strong> ·
                  含模拟投递
                </span>
                {status !== "draft" && (
                  <button
                    disabled={stale}
                    onClick={() =>
                      act("试运行", async () => {
                        const result = await api.preview(base);
                        setPreview(
                          result.error || result.preview || "没有生成预览",
                        );
                      })
                    }
                  >
                    试运行
                  </button>
                )}
              </div>
            )}
            {preview && (
              <section className="preview-panel">
                <div className="panel-head">
                  <div>
                    <strong>试运行预览</strong>
                    <small>不投递、不计费</small>
                  </div>
                  <div className="row">
                    <CopyButton value={preview} label="复制预览" compact />
                    <button
                      className="icon"
                      aria-label="关闭预览"
                      title="关闭预览"
                      onClick={() => setPreview(undefined)}
                    >
                      <X />
                    </button>
                  </div>
                </div>
                <pre className="preview">{preview}</pre>
              </section>
            )}
            <div className="actions row">
              <span className="action-status">
                {base && dirty
                  ? "保存为新版本"
                  : status === "validated"
                    ? "校验通过"
                    : status === "published"
                      ? "已锁定版本 v" + base?.version
                      : base
                        ? "已保存"
                        : "尚未保存"}
              </span>
              {!changed && base && status !== "archived" && (
                <button disabled={stale} onClick={() => void archive(base)}>
                  归档
                </button>
              )}
              {changed && (
                <button
                  disabled={stale}
                  onClick={() => act("保存中", () => save(false))}
                >
                  <Save />
                  保存草稿
                </button>
              )}
              {status === "draft" && (
                <button
                  disabled={stale}
                  className="primary"
                  onClick={() => act("校验中", () => save(true))}
                >
                  <CheckCheck />
                  {changed ? "保存并校验" : "校验简报"}
                </button>
              )}
              {status === "validated" && base && (
                <button
                  disabled={stale}
                  className="primary"
                  onClick={() => void publish(base)}
                >
                  <Upload />
                  发布版本
                </button>
              )}
              {status === "published" && base && (
                <button
                  disabled={stale}
                  className="primary"
                  onClick={() => void run(base)}
                >
                  <Play />
                  立即运行
                </button>
              )}
            </div>
          </section>
        </div>
        <section className="card tools">
          <div className="spread">
            <h2>
              <Blocks />
              工具目录
            </h2>
            <strong className="counter">{d.tools.length} / 6 已选</strong>
          </div>
          <div className="toolrows">
            {tools.map((t) => {
              const { icon: Icon, title, tone, desc } = catalogue[t];
              const on = d.tools.includes(t);
              return (
                <button
                  role="switch"
                  aria-checked={on}
                  key={t}
                  className={"tool-row" + (on ? " on" : "")}
                  onClick={() => toggle(t)}
                >
                  <span
                    className="tile"
                    style={{ color: tone, background: tone + "14" }}
                  >
                    <Icon />
                  </span>
                  <span className="tool-copy">
                    <span className="tool-title">
                      {title}
                      {t === "send_digest" && (
                        <span className="required-tag">必需</span>
                      )}
                    </span>
                    <span className="tool-desc">{desc}</span>
                    <code>{t}</code>
                  </span>
                  <span className="switch" aria-hidden="true" />
                </button>
              );
            })}
          </div>
          {field("tools")}
          <div className="guard">
            <ShieldCheck />
            <div>
              <strong>投递保护</strong>
              <p>
                {d.autonomy_level === 2
                  ? "同一版本完成 3 次无异常投递后，仅允许向本人自动投递。"
                  : "投递前需通过策略检查，并由人工审批。"}
              </p>
            </div>
          </div>
        </section>
      </div>
    </>
  );
}