import {
  Preferences,
  readOptions,
  OutputFields,
  rankNames,
} from "./Preferences";
import { DigestPreview } from "./DigestPreview";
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
  language: "zh",
  brief_style: "standard",
  ranking: "recent",
  news_mode: "offline",
  search_mode: "free",
  search_depth: "turbo",
  news_query: "",
  news_days: 7,
  news_limit: 5,
  use_ai: true,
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
  if (d.news_mode === "online") {
    if (
      d.search_mode &&
      d.search_mode !== "free" &&
      !d.tools.includes("search_web")
    )
      e.tools = "AI 联网和混合搜索需要启用网页搜索";
    if (!d.news_query.trim() || /@|:\/\/|\d{10}/.test(d.news_query))
      e.news_query = "请填写公开关键词，避免网址、邮箱或电话号码";
    if (!d.tools.some((t) => t === "search_web" || t === "read_feed"))
      e.tools = "联网时请至少开启网页搜索或订阅源读取";
  }
  return e;
}
const searchNames = { free: "免费联网", ai: "AI 联网", hybrid: "混合搜索" };
function suggestQuery(prompt: string) {
  if (prompt.includes("净水器") && prompt.includes("竞品"))
    return "净水器竞品产品";
  const topic = prompt.match(
    /DeepSeek|OpenAI|ChatGPT|Claude|Gemini|英伟达|特斯拉|机器人|半导体|量子计算|新能源汽车|大模型/i,
  );
  if (topic) return topic[0];
  if (/人工智能|\bai\b|AI领域|AI新闻/i.test(prompt)) return "人工智能";
  return "";
}
function fromSpec(s?: Spec): Draft {
  if (!s) return blank;
  const {
    name,
    prompt,
    tools,
    owner_id,
    schedule,
    autonomy_level,
    news_mode,
    search_mode,
    search_depth,
    news_query,
    news_days,
    news_limit,
    use_ai,
    language,
    brief_style,
    ranking,
  } = s;
  return {
    name,
    prompt,
    tools,
    owner_id,
    schedule,
    autonomy_level,
    news_mode,
    search_mode,
    search_depth,
    news_query,
    news_days,
    news_limit,
    use_ai,
    language,
    brief_style,
    ranking,
  };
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
  const [previewFailed, setPreviewFailed] = useState(false);
  const [collecting, setCollecting] = useState(false);
  const online = d.news_mode === "online";
  const prefKey = "af.prefs." + ws.workspace_id + "." + user.username;
  const [pro, setPro] = useState(
    () => localStorage.getItem(prefKey + ".view") === "pro",
  );
  function mode(next: boolean) {
    setPro(next);
    localStorage.setItem(prefKey + ".view", next ? "pro" : "basic");
  }
  const [hints, hint] = useState<Partial<Draft>>({});
  const [hintError, setHintError] = useState("");
  useEffect(() => {
    hint({});
    setHintError("");
    if (step === 1 || !d.prompt.trim()) return;
    let current = true;
    const timer = window.setTimeout(async () => {
      try {
        const patch = await api.interpret(d.prompt);
        if (current) hint(patch);
      } catch (e) {
        if (current && e instanceof ApiError && e.code === 422)
          setHintError(e.fields.join(" "));
      }
    }, 350);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [d.prompt, step]);
  const mismatches = (Object.keys(hints) as (keyof Draft)[]).filter(
    (k) =>
      k !== "news_mode" && (online || k === "schedule") && hints[k] !== d[k],
  );
  function applyHints() {
    const values = { ...hints };
    delete values.news_mode;
    update(values);
    bump();
    move(2);
  }

  const legacyTime = d.prompt.match(/工作日.*?(\d{1,2})[:：](\d{2})/);
  const timeHint =
    base &&
    !/UTC|GMT|世界时/i.test(d.prompt) &&
    legacyTime &&
    +legacyTime[1] < 24 &&
    d.schedule === base.schedule &&
    d.schedule === [+legacyTime[2], +legacyTime[1], "*", "*", "1-5"].join(" ")
      ? legacyTime
      : null;
  async function tryPreview(spec: Spec) {
    setPreview(undefined);
    setCollecting(true);
    setPreviewFailed(false);
    try {
      const result = await api.preview(spec);
      if (result.error || !result.preview) {
        setPreviewFailed(true);
        window.requestAnimationFrame(() =>
          document
            .querySelector(".news-error")
            ?.scrollIntoView({ block: "center" }),
        );
        setPreview(result.error || "未生成内容，请重新试运行。");
        return false;
      }
      setPreview(result.preview);
      window.requestAnimationFrame(() =>
        document
          .querySelector(".form .preview-panel")
          ?.scrollIntoView({ block: "nearest" }),
      );
      return true;
    } catch (e) {
      setPreviewFailed(true);
      setPreview("这次试运行未完成。请确认本地服务已连接后重试。");
      throw e;
    } finally {
      setCollecting(false);
    }
  }
  const assisted = !!d.search_mode && d.search_mode !== "free";
  const [provider, setProvider] = useState("");
  const [modelHint, setModelHint] = useState<string>();
  useEffect(() => {
    if (!online || (!d.use_ai && !assisted)) return;
    let current = true;
    api
      .model()
      .then((m) => {
        if (current) setProvider(m.provider);
        if (current) setModelHint(m.api_key_set ? m.model : "");
      })
      .catch(() => {
        if (current) setModelHint(undefined);
      });
    return () => {
      current = false;
    };
  }, [online, d.use_ai, assisted]);
  const originalTools = useRef<Tool[]>([]);
  function chooseMode(live: boolean) {
    if (live === online) return;
    if (!live) {
      update({
        news_mode: "offline",
        tools: originalTools.current.length ? originalTools.current : d.tools,
      });
      return;
    }
    originalTools.current = d.tools;
    update({
      news_mode: "online",
      news_query: d.news_query || suggestQuery(d.prompt),
      tools: [
        "search_web",
        "read_feed",
        "fetch_page",
        ...(d.tools.includes("diff_snapshot")
          ? ["diff_snapshot" as const]
          : []),
        "send_digest",
      ],
    });
  }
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
    set({ ...blank, ...cache.d });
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
    originalTools.current = [];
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
      const [generated, patch] = await Promise.all([
        api.draft(d.prompt),
        api.interpret(d.prompt),
      ]);
      const prefs = readOptions(prefKey);
      const draft: Draft = { ...generated, ...prefs, ...patch };
      const index = examples.indexOf(d.prompt);
      if (index >= 0) draft.name = exampleNames[index];
      if (base || d.name) {
        draft.news_mode = patch.news_mode || d.news_mode;
        draft.search_mode = d.search_mode || "free";
        draft.search_depth = d.search_depth || "turbo";
        draft.use_ai = patch.use_ai ?? d.use_ai;
        draft.news_days = patch.news_days ?? d.news_days;
        draft.news_limit = patch.news_limit ?? d.news_limit;
        draft.brief_style = patch.brief_style || d.brief_style;
        draft.ranking = patch.ranking || d.ranking;
        draft.language = patch.language || d.language;
        draft.owner_id = d.owner_id;
        draft.autonomy_level = d.autonomy_level;
      }
      if (draft.tools.includes("parse_document")) draft.news_mode = "offline";
      if (draft.news_mode === "online") {
        if (online) draft.tools = d.tools;
        else if (!draft.tools.includes("read_feed"))
          draft.tools.splice(1, 0, "read_feed");
      }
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
    if (e.tools || e.owner_id) mode(true);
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
        if (!(await tryPreview(checked))) {
          toast("校验已通过，试运行未完成。", "warning");
          return;
        }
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
      message:
        "发布后该版本将锁定，可用于定时运行或立即运行。" +
        (online && (d.use_ai || assisted)
          ? "联网运行会调用已配置的模型，可能产生费用。"
          : ""),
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
        if (error instanceof TypeError) throw error;
        if (!(error instanceof ApiError) || error.code >= 500)
          throw new Error(
            "运行结果暂时未知，请先查看运行记录。重试会复用本次请求编号。",
          );
        throw error;
      }
      sessionStorage.removeItem(token);
      toast(
        r.state === "cancelled" ? "已取消运行" : "已创建运行任务",
        "success",
      );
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
    language: "摘要语言",
    brief_style: "简报格式",
    ranking: "新闻排序",
    news_mode: "采集模式",
    search_mode: "搜索方式",
    search_depth: "搜索深度",
    news_query: "搜索关键词",
    news_days: "时间范围（天）",
    news_limit: "新闻条数",
    use_ai: "AI 摘要",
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
      <div className="editor-options">
        <div className="mode-picker" role="group" aria-label="编辑模式">
          <button aria-pressed={!pro} onClick={() => mode(false)}>
            普通模式
          </button>
          <button aria-pressed={pro} onClick={() => mode(true)}>
            专业模式
          </button>
        </div>
        <Preferences
          storageKey={prefKey}
          admin={user.role === "admin"}
          modelSettings={() => void go(3, "")}
        />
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
        <div className={"studio grid step-" + step + (pro ? "" : " basic")}>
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
                草稿在本机生成，默认采用北京时间。下一步可选择离线模拟或联网采集。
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
              {status !== "archived" && !stale && mismatches.length > 0 && (
                <div className="intent-note">
                  <div>
                    <strong>需求与配置有差异</strong>
                    <p>
                      {mismatches
                        .map(
                          (k) =>
                            names[k] +
                            " · " +
                            (k === "schedule"
                              ? summary(String(hints[k]))
                              : k === "ranking"
                                ? rankNames[hints[k] as Draft["ranking"]]
                                : k === "language"
                                  ? hints[k] === "en"
                                    ? "英文"
                                    : "中文"
                                  : k === "brief_style"
                                    ? hints[k] === "analysis"
                                      ? "影响分析"
                                      : "一句话速览"
                                    : k === "use_ai"
                                      ? "仅摘录"
                                      : String(hints[k])),
                        )
                        .join("，")}
                    </p>
                  </div>
                  <button onClick={applyHints}>按需求调整</button>
                </div>
              )}
              {hintError && (
                <p role="alert" className="notice warning">
                  {hintError}
                </p>
              )}
              {step !== 2 && base && (
                <div className="review-box">
                  <p>{d.prompt}</p>
                  <b>{summary(d.schedule)}</b>
                  <p className="mode-status">
                    {online
                      ? "联网采集 · " +
                        d.news_query +
                        " · 近 " +
                        d.news_days +
                        " 天 · 最多 " +
                        d.news_limit +
                        " 条" +
                        " · " +
                        rankNames[d.ranking] +
                        " · " +
                        searchNames[d.search_mode || "free"] +
                        (assisted ? "（可能计费）" : "") +
                        (!d.use_ai
                          ? " · 新闻摘录"
                          : modelHint === ""
                            ? " · 使用新闻摘录"
                            : " · AI " +
                              (d.language === "en" ? "英文" : "中文") +
                              "摘要，可能计费")
                      : "离线模拟 · 不联网，不调用 AI"}
                  </p>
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
                  <div className="wide news-settings">
                    <div className="spread">
                      <strong>采集模式</strong>
                      <div
                        className="mode-picker"
                        role="group"
                        aria-label="采集模式"
                      >
                        <button
                          type="button"
                          aria-pressed={!online}
                          onClick={() => chooseMode(false)}
                        >
                          离线模拟
                        </button>
                        <button
                          type="button"
                          aria-pressed={online}
                          onClick={() => chooseMode(true)}
                        >
                          <Globe />
                          联网采集
                        </button>
                      </div>
                    </div>
                    {online ? (
                      <>
                        <div className="news-grid">
                          <label>
                            搜索方式
                            <select
                              value={d.search_mode || "free"}
                              onChange={(e) => {
                                const mode = e.target
                                  .value as Draft["search_mode"];
                                update({
                                  search_mode: mode,
                                  ...(mode !== "free" &&
                                  !d.tools.includes("search_web")
                                    ? { tools: ["search_web", ...d.tools] }
                                    : {}),
                                });
                              }}
                            >
                              {Object.entries(searchNames).map(
                                ([key, label]) => (
                                  <option key={key} value={key}>
                                    {label}
                                  </option>
                                ),
                              )}
                            </select>
                          </label>
                          {assisted && (
                            <label>
                              搜索深度
                              <select
                                value={d.search_depth || "turbo"}
                                onChange={(e) =>
                                  update({
                                    search_depth: e.target
                                      .value as Draft["search_depth"],
                                  })
                                }
                              >
                                <option value="turbo">快速搜索</option>
                                <option value="max">综合搜索</option>
                                <option value="agent">深度搜索</option>
                              </select>
                            </label>
                          )}
                        </div>
                        {assisted && (
                          <p role="status">
                            {d.search_mode === "hybrid"
                              ? "同时运行免费检索与 AI 检索，合并去重。"
                              : "优先使用 AI 检索。"}
                            {modelHint === ""
                              ? "未配置密钥，将回退到免费联网。"
                              : provider === "qwen"
                                ? "千问使用百炼原生搜索，深度模式需模型支持多轮检索。"
                                : "DeepSeek 拆解关键词，本机按深度检索 2、4 或 6 组。"}
                            检索词会提交模型。每次预览或运行最多发起 1 次 AI
                            检索请求，桌面版每月限 100
                            次。模型和搜索工具可能计费，摘要另计。失败时自动尝试免费联网。
                          </p>
                        )}
                        <div className="news-grid">
                          <label>
                            搜索关键词
                            <input
                              maxLength={80}
                              placeholder="例如 人工智能"
                              value={d.news_query}
                              onChange={(e) =>
                                update({ news_query: e.target.value })
                              }
                            />
                            {field("news_query")}
                          </label>
                          <label>
                            时间范围
                            <select
                              value={d.news_days}
                              onChange={(e) =>
                                update({ news_days: +e.target.value })
                              }
                            >
                              {[1, 3, 7, 30].map((n) => (
                                <option key={n} value={n}>
                                  {n === 1 ? "24 小时" : "近 " + n + " 天"}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label>
                            最多条数
                            <select
                              value={d.news_limit}
                              onChange={(e) =>
                                update({ news_limit: +e.target.value })
                              }
                            >
                              {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
                                <option key={n} value={n}>
                                  {n} 条
                                </option>
                              ))}
                            </select>
                          </label>
                        </div>
                        <OutputFields d={d} change={update} />
                        <p>
                          {d.tools.includes("search_web")
                            ? "搜索词可能发送至必应和 Google 新闻。"
                            : ""}
                          {d.tools.includes("read_feed")
                            ? "按需读取 IT之家、量子位订阅源。"
                            : ""}
                          {d.tools.includes("search_web") &&
                            (!d.use_ai || modelHint === "") &&
                            "免费联网可用顿号分隔主题（最多 6 组），结果不足时补查网页。末尾加 site:pku.edu.cn 可限定直链域名。"}
                          请勿填写私人信息。
                        </p>
                        <button
                          className={"ai-option " + (d.use_ai ? "on" : "")}
                          role="switch"
                          aria-checked={d.use_ai}
                          onClick={() => update({ use_ai: !d.use_ai })}
                        >
                          <Sparkles />
                          AI 生成简报
                          <span className="switch" />
                        </button>
                        <p>
                          {d.use_ai
                            ? modelHint === ""
                              ? "未配置 API Key，本次将显示新闻摘录。管理员可在「模型设置」中添加密钥。"
                              : "预览和正式运行会将新闻材料发给" +
                                (modelHint || "已配置的模型") +
                                "，可能产生费用。调用失败时显示原文摘录。"
                            : "不额外调用模型生成简报，保留采集内容和来源。"}
                        </p>
                      </>
                    ) : (
                      <p>使用本地示例检查流程和版式，不联网、不调用模型。</p>
                    )}
                  </div>
                  {timeHint && (
                    <div className="wide notice warning">
                      当前计划为{summary(d.schedule)}
                      ，与需求中的时间可能不一致。
                      <button
                        onClick={() => {
                          const h = +timeHint[1];
                          update({
                            schedule: [
                              +timeHint[2],
                              (h + 16) % 24,
                              "*",
                              "*",
                              h < 8 ? "0-4" : "1-5",
                            ].join(" "),
                          });
                          bump();
                        }}
                      >
                        改为北京时间 {String(+timeHint[1]).padStart(2, "0")}:
                        {timeHint[2]}
                      </button>
                    </div>
                  )}
                  <Schedule
                    professional={pro}
                    key={revision}
                    cron={d.schedule}
                    change={(schedule) => update({ schedule })}
                  />
                  {field("schedule")}
                  {pro ? (
                    <>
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
                    </>
                  ) : (
                    <div className="wide safe-default">
                      <ShieldCheck />
                      <div>
                        <b>
                          {d.autonomy_level === 2
                            ? "满足条件时自动投递给本人"
                            : "投递前需要人工确认"}
                        </b>
                        <p>
                          收件人 {d.owner_id} ·{" "}
                          {online ? "联网采集" : "本地演练"} · 模拟投递
                        </p>
                      </div>
                      <button onClick={() => mode(true)}>高级设置</button>
                    </div>
                  )}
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
                    工具模拟费用{" "}
                    <strong>${base.estimated_cost_usd.toFixed(4)}</strong> ·
                    含模拟投递，不含模型费用
                  </span>
                  {status !== "draft" && (
                    <button
                      disabled={stale}
                      onClick={() =>
                        act(online ? "正在采集新闻" : "试运行", async () => {
                          await tryPreview(base);
                        })
                      }
                    >
                      试运行
                    </button>
                  )}
                </div>
              )}
              {collecting && (
                <p role="status" className="muted">
                  {online
                    ? "正在检索、核对来源并整理简报…"
                    : "正在生成离线示例…"}
                </p>
              )}
              {preview && (
                <section className="preview-panel">
                  <div className="panel-head">
                    <div>
                      <strong>试运行预览</strong>
                      <small>
                        {online && (d.use_ai || assisted) && modelHint !== ""
                          ? "不投递 · 模型可能计费"
                          : "仅供预览 · 不投递"}
                      </small>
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
                  {previewFailed ? (
                    <div className="news-error" role="alert">
                      <strong>
                        {preview.includes("已取消")
                          ? "试运行已取消"
                          : "试运行未完成"}
                      </strong>
                      <p>{preview}</p>
                      {base && (
                        <button
                          disabled={stale}
                          onClick={() =>
                            act("重试预览", async () => {
                              await tryPreview(base);
                            })
                          }
                        >
                          重新试运行
                        </button>
                      )}
                      {online && (
                        <button
                          onClick={() => {
                            chooseMode(false);
                            move(2);
                          }}
                        >
                          改用离线模拟
                        </button>
                      )}
                    </div>
                  ) : (
                    <DigestPreview text={preview} />
                  )}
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
                    onClick={() =>
                      act(online ? "正在联网采集并生成简报" : "校验中", () =>
                        save(true),
                      )
                    }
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
          <section hidden={step !== 2 || !pro} className="card tools">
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
                    disabled={online && t === "parse_document"}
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
                      <span className="tool-desc">
                        {t === "parse_document"
                          ? "仅支持离线模拟"
                          : online && t === "fetch_page"
                            ? "读取一篇受信站点正文"
                            : online && t === "read_feed"
                              ? "IT之家、量子位"
                              : online && t === "search_web"
                                ? "必应新闻、Google 新闻"
                                : desc}
                      </span>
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
