import { useState } from "react";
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
  ChevronDown,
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

const catalogue = {
  search_web: [Globe, "网页搜索", "#426be5"],
  fetch_page: [FileText, "页面抓取", "#7455d9"],
  read_feed: [Rss, "订阅源读取", "#e58222"],
  parse_document: [FileSearch, "文档解析", "#158b85"],
  diff_snapshot: [GitCompareArrows, "快照对比", "#c24e99"],
  send_digest: [Send, "简报投递", "#4f59d7"],
} as const;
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
  function switchSpec(s?: Spec) {
    if (dirty && !confirm("放弃当前未保存的修改？")) return;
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
    } catch (e) {
      if (e instanceof ApiError) fail(e.fields);
      throw e;
    } finally {
      await refresh();
      if (s) setVersions((await api.versions(s.id)).reverse());
    }
  }
  function publish(s: Spec) {
    void act("发布版本", async () => {
      const latest = (await api.versions(s.id)).at(-1);
      if (latest?.version !== s.version || latest.status !== "validated") {
        await refresh();
        throw new Error("版本已更新，请重新选择。");
      }
      load(await api.publish(s));
      await refresh();
    });
  }
  function run(s: Spec) {
    if (
      s.autonomy_level === 2 &&
      !confirm("L2 前三次需人工审批，之后可能自动模拟投递给本人，确认运行？")
    )
      return;
    void act("运行简报", async () => {
      const r = await api.run(s);
      await go(1, r.id);
    });
  }
  function archive(s: Spec) {
    if (
      !confirm(
        "归档会停止这份简报的调度并取消其所有待审批运行，历史记录会保留。确认归档？",
      )
    )
      return;
    void act("归档中", async () => {
      load(await api.archive(s));
      await refresh();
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
  return (
    <>
      <div className="title">
        <div>
          <h1>简报工作室</h1>
          <p>用自然语言描述需求，配置并发布你的简报智能体。</p>
        </div>
        <div className="row">
          <select
            className="pick"
            aria-label="选择简报"
            value={base?.id || ""}
            onChange={(e) =>
              switchSpec(specs.find((s) => s.id === e.target.value))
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
          <button onClick={() => switchSpec()}>
            <Plus />
            新建
          </button>
        </div>
      </div>
      {stale && (
        <p className="notice">
          当前为历史版本或记录已更新，请重新打开最新版本后操作。
          <button onClick={() => switchSpec(current)}>打开最新版本</button>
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
              <label className="examples">
                使用示例
                <ChevronDown />
                <select
                  aria-label="使用示例"
                  value=""
                  onChange={(e) => update({ prompt: e.target.value })}
                >
                  <option value="" disabled>
                    选择示例
                  </option>
                  {["AI 行业日报", "技术博客追踪", "PDF 报告对比"].map(
                    (x, i) => (
                      <option key={x} value={examples[i]}>
                        {x}
                      </option>
                    ),
                  )}
                </select>
              </label>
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
                      switchSpec(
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
                {field("schedule")}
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
              <section>
                <div className="spread">
                  <strong>试运行预览 · 不投递、不计费</strong>
                  <button onClick={() => setPreview(undefined)}>
                    关闭预览
                  </button>
                </div>
                <pre className="preview">{preview}</pre>
              </section>
            )}
            <div className="actions row">
              <span className="muted">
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
                <button disabled={stale} onClick={() => archive(base)}>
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
                  onClick={() => publish(base)}
                >
                  <Upload />
                  发布版本
                </button>
              )}
              {status === "published" && base && (
                <button
                  disabled={stale}
                  className="primary"
                  onClick={() => run(base)}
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
              const [Icon, title, tone] = catalogue[t];
              return (
                <button
                  role="switch"
                  aria-checked={d.tools.includes(t)}
                  key={t}
                  onClick={() => toggle(t)}
                >
                  <span
                    className="tile"
                    style={{ color: tone, background: tone + "13" }}
                  >
                    <Icon />
                  </span>
                  <span>
                    {title}
                    <code>{t}</code>
                  </span>
                  <i />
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
