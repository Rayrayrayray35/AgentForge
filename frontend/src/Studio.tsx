import { useReducer, useState, useEffect, useRef } from "react";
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
  type User,
  type Workspace,
} from "./api/client";
import { StateBadge, type Act } from "./shared";
import { CopyButton, useConfirm, useToast } from "./ui";

import Schedule, { NextTimes, summary } from "./Schedule";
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
const exampleNames = [
  "AI 行业日报",
  "技术博客追踪",
  "PDF 报告对比",
  "竞品动态追踪",
  "科研论文周报",
  "政策公告月报",
  "校园资讯汇总",
];
const examples = [
  "工作日北京时间 08:30 汇总人工智能领域的三条重要动态，标明出处并生成中文简报。",
  "整理技术博客的 RSS 更新，按主题归类并标注变化。",
  "提取最新 PDF report 的关键数据，与上次快照对比。",
  "每天北京时间 10:00 汇总竞品的产品公告和版本变化，列出来源。",
  "每周五北京时间 15:00 汇总人工智能论文更新，提炼研究结论与引用。",
  "每月1日北京时间 09:00 汇总本月政策公告与实施日期。",
  "每天北京时间 18:00 汇总高校招生、竞赛和奖学金公告。",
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
function fromSpec(s?: Spec): Draft {
  if (!s) return blank;
  const { name, prompt, tools, owner_id, schedule, autonomy_level } = s;
  return { name, prompt, tools, owner_id, schedule, autonomy_level };
}
type Recovery = {
  d: Draft;
  step: number;
  at: number;
  version?: number;
  status?: string;
};
function readDraft(key: string): Recovery | undefined {
  try {
    const data = JSON.parse(localStorage.getItem(key) || "null");
    if (
      data?.d &&
      Array.isArray(data.d.tools) &&
      Date.now() - data.at < 7 * 86400000
    )
      return data;
    localStorage.removeItem(key);
  } catch {
    /* The browser may forbid storage. */
  }
}
interface Props {
  user: User;
  focus: string;
  canEdit: boolean;
  ws: Workspace;

  specs: Spec[];
  act: Act;
  refresh: () => Promise<void>;
  go: (tab: number, id: string) => Promise<void>;
}
export default function Studio({
  specs,
  act,
  refresh,
  go,
  user,
  focus,
  canEdit,
  ws,
}: Props) {
  const confirm = useConfirm();
  const toast = useToast();
  const [, forceRender] = useReducer((v: number) => v + 1, 0);
  const initial = specs.find((item) => item.id === focus);
  const [step, setStep] = useState(
    !initial
      ? 1
      : initial.status === "published" || initial.status === "archived"
        ? 4
        : initial.status === "validated"
          ? 3
          : 2,
  );
  const [d, set] = useState<Draft>(() => fromSpec(initial)),
    [base, setBase] = useState<Spec | undefined>(initial),
    [dirty, mark] = useState(false),
    [errors, show] = useState<Errors>({});
  const [preview, setPreview] = useState<string>();
  const [versions, setVersions] = useState<Spec[]>([]);
  const key =
    "af.draft." +
    ws.workspace_id +
    "." +
    user.username +
    "." +
    (base?.id || "new");
  const [recover, setRecover] = useState(() =>
    canEdit ? readDraft(key) : undefined,
  );
  const [local, setLocal] = useState("");
  const [revision, bump] = useReducer((n: number) => n + 1, 0);
  useEffect(() => {
    if (initial && !versions.length)
      api
        .versions(initial.id)
        .then((rows) => setVersions(rows.reverse()))
        .catch(() => toast("历史加载失败，请刷新", "warning"));
  }, [initial?.id]);
  useEffect(() => {
    if (!dirty || !canEdit || recover) {
      latestWrite.current = () => {};
      return;
    }
    setLocal("正在保存到本机…");
    const write = () => {
      try {
        localStorage.setItem(
          key,
          JSON.stringify({
            d,
            step,
            at: Date.now(),
            version: base?.version,
            status: base?.status,
          }),
        );
        return true;
      } catch {
        return false;
      }
    };
    const flush = () => {
      if (!cleared.current) write();
    };
    latestWrite.current = flush;
    const timer = setTimeout(
      () => setLocal(write() ? "已暂存到此浏览器" : "暂存失败，请手动保存"),
      800,
    );
    window.addEventListener("pagehide", flush);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("pagehide", flush);
    };
  }, [dirty, d, key, step, canEdit, recover]);
  const cleared = useRef(false);
  const latestWrite = useRef<() => void>(() => {});
  useEffect(() => () => latestWrite.current(), []);

  function discard() {
    cleared.current = true;
    setRecover(undefined);
    setLocal("");
    try {
      localStorage.removeItem(key);
    } catch {}
  }
  function move(next: number) {
    setStep(next);
    window.scrollTo(0, 0);
    document.querySelector(".content")?.scrollTo(0, 0);
  }
  function restore(cache: Recovery) {
    const conflict =
      base?.version !== cache.version || base?.status !== cache.status;
    if (conflict) {
      toast("版本已变化，请核对当前版本后重新编辑", "warning");
      return;
    }
    cleared.current = false;
    set(cache.d);
    mark(true);
    setRecover(undefined);
    bump();
    move(cache.step === 1 ? 1 : 2);
  }
  const update = (patch: Partial<Draft>) => {
    setPreview(undefined);
    cleared.current = false;
    set({ ...d, ...patch });
    mark(true);
    show({});
  };
  function load(s?: Spec) {
    setPreview(undefined);
    setBase(s);
    discard();
    set(fromSpec(s));
    bump();
    if (s && location.hash.startsWith("#editor"))
      history.replaceState(null, "", "#editor/" + s.id);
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
    move(!s ? 1 : s.status === "validated" ? 3 : s.status === "draft" ? 2 : 4);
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
    errors[key] && (
      <small id={key + "-error"} role="alert">
        {errors[key]}
      </small>
    );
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
      const draft = await api.draft(d.prompt);
      const index = examples.indexOf(d.prompt);
      if (index >= 0) draft.name = exampleNames[index];
      cleared.current = false;
      set(draft);
      bump();
      move(2);
      mark(true);
      show({});
    });
  }
  async function save(validate: boolean) {
    const e = check(d);
    show(e);
    if (Object.keys(e).length) {
      setTimeout(() => {
        const field = document.querySelector<HTMLElement>(
          ".form [role=alert], .tools [role=alert]",
        );
        field
          ?.closest("label")
          ?.querySelector<HTMLElement>("input,textarea,select")
          ?.focus();
        field?.scrollIntoView({ block: "center" });
      }, 10);
      return;
    }
    await api.schedulePreview(d.schedule);
    if (base?.status === "published" && dirty) {
      if (
        !(await confirm({
          title: "保存新版本？",
          message: "保存后原简报将暂停定时，重新发布后恢复。历史版本会保留。",
          confirmLabel: "保存新版本",
          tone: "primary",
        }))
      )
        return;
    }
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
        const checked = {
          ...s,
          status: "validated",
          estimated_cost_usd: result.estimated_cost_usd,
        };
        load(checked);
        move(3);
        const resultPreview = await api.preview(checked);
        setPreview(
          resultPreview.error || resultPreview.preview || "没有生成预览",
        );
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
      move(4);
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
      const token =
        "af.run." +
        ws.workspace_id +
        "." +
        user.username +
        "." +
        s.id +
        "." +
        s.version;
      const id = sessionStorage.getItem(token) || crypto.randomUUID();
      sessionStorage.setItem(token, id);
      let r;
      try {
        r = await api.run(s, id);
      } catch (error) {
        if (error instanceof ApiError && error.code < 500)
          sessionStorage.removeItem(token);
        if (error instanceof ApiError && error.code === 409) {
          await go(1, "");
          throw new Error("请求已处理或版本已改变，请先核对运行记录。");
        }
        if (!(error instanceof ApiError) || error.code >= 500)
          throw new Error(
            "运行结果暂时未知，请先查看运行记录。重试会复用本次请求编号。",
          );
        throw error;
      }
      sessionStorage.removeItem(token);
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
      move(4);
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
  if (focus && !initial && !base)
    return <p>未找到这份简报，请返回简报列表。</p>;
  if (!canEdit)
    return (
      <section className="card">
        <h2>{initial?.name || "简报详情"}</h2>
        <p>{initial?.prompt}</p>
        {initial && <p>{summary(initial.schedule)}</p>}
        <button onClick={() => go(2, "")}>查看审批</button>
      </section>
    );
  return (
    <>
      <div className="between title">
        <h1>{base ? base.name : "创建简报"}</h1>
        <small role="status">{dirty ? local : ""}</small>
      </div>
      <ol className="steps">
        {["描述需求", "配置任务", "预览确认", "发布结果"].map((name, i) => (
          <li
            key={name}
            aria-current={step === i + 1 ? "step" : undefined}
            className={i < step ? "done" : ""}
          >
            {i + 1} · {name}
          </li>
        ))}
      </ol>
      {recover && (
        <section className="notice warning">
          <span>
            发现本机草稿 · {recover.d.name || recover.d.prompt?.slice(0, 30)}
            （保留 7 天）
          </span>
          <button onClick={() => restore(recover)}>恢复草稿</button>
          <button
            onClick={async () => {
              if (
                await confirm({
                  title: "丢弃本机草稿？",
                  message: "这只会移除此浏览器暂存的修改。",
                  confirmLabel: "丢弃暂存",
                  tone: "danger",
                })
              )
                discard();
            }}
          >
            丢弃暂存
          </button>
        </section>
      )}
      <fieldset disabled={!!recover}>
        {stale && (
          <p className="notice warning">
            当前为历史版本或记录已更新，请重新打开最新版本后操作。
            <button onClick={() => void switchSpec(current)}>
              打开最新版本
            </button>
          </p>
        )}
        <div className={"studio grid step-" + step}>
          <div className="stack">
            <section hidden={step !== 1} className="card composer">
              <div className="spread">
                <h2>
                  <Sparkles />
                  描述需求
                </h2>
              </div>
              <div className="examples-row">
                <span className="examples-label">从模板开始</span>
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
                    "例如，工作日北京时间 08:30 汇总人工智能领域的三条重要动态，标明出处并生成中文简报。"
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
              <p className="muted">
                输入主题、来源和频率，或选择模板后生成草稿。配置了模型时可能向服务商发送需求，请勿输入敏感信息。
              </p>
              {d.name && <button onClick={() => move(2)}>继续配置</button>}
            </section>
            <section hidden={step === 1} className="card form">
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
              {step !== 2 && base && (
                <div className="review-box">
                  <p>{d.prompt}</p>
                  <b>{summary(d.schedule)}</b>
                  <p>
                    模拟收件人 · {d.owner_id}　
                    {d.autonomy_level === 2
                      ? "满足条件后可自动投递"
                      : "需要人工审批"}
                  </p>
                  {status !== "archived" && <NextTimes cron={d.schedule} />}
                  {step === 4 && (
                    <p>
                      {status === "archived"
                        ? "已归档，历史记录仍可查询。"
                        : ws.scheduler_error
                          ? "调度异常，请联系管理员。"
                          : ws.scheduled
                            ? "定时已启用，请保持程序运行。"
                            : "定时已暂停，可立即运行或由管理员启用定时。"}
                    </p>
                  )}
                </div>
              )}
              {step === 2 && (
                <div className="fields">
                  <label className="wide">
                    简报名称
                    <input
                      aria-label="简报名称"
                      aria-invalid={!!errors.name}
                      aria-describedby={errors.name ? "name-error" : undefined}
                      maxLength={120}
                      value={d.name}
                      onChange={(e) => update({ name: e.target.value })}
                    />
                    {field("name")}
                  </label>
                  <label className="wide">
                    需求内容
                    <textarea
                      maxLength={500}
                      value={d.prompt}
                      onChange={(e) => update({ prompt: e.target.value })}
                    />
                    {field("prompt")}
                  </label>
                  <Schedule
                    key={revision}
                    cron={d.schedule}
                    change={(schedule) => update({ schedule })}
                  />
                  {field("schedule")}
                  <label>
                    任务负责人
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
                      onChange={(e) =>
                        update({ autonomy_level: +e.target.value })
                      }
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
              )}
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
                {step === 2 && <button onClick={() => move(1)}>上一步</button>}
                {step !== 2 && base && !stale && (
                  <button onClick={() => move(2)}>
                    {status === "archived" ? "创建新版本" : "编辑配置"}
                  </button>
                )}
                {step === 2 && !changed && status !== "draft" && (
                  <button onClick={() => move(status === "validated" ? 3 : 4)}>
                    返回详情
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
                    {changed ? "保存并预览" : "校验并预览"}
                  </button>
                )}
                {step === 3 && status === "validated" && base && (
                  <button
                    disabled={stale}
                    className="primary"
                    onClick={() => void publish(base)}
                  >
                    <Upload />
                    发布版本
                  </button>
                )}
                {step === 4 && status === "published" && base && (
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
          <section hidden={step !== 2} className="card tools">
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
      </fieldset>
    </>
  );
}
