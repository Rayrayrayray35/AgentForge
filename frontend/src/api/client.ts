export const tools = [
  "search_web",
  "fetch_page",
  "read_feed",
  "parse_document",
  "diff_snapshot",
  "send_digest",
] as const;
export type Tool = (typeof tools)[number];
export interface Draft {
  name: string;
  prompt: string;
  schedule: string;
  owner_id: string;
  autonomy_level: number;
  language: "zh" | "en";
  brief_style: "standard" | "analysis" | "short";
  ranking: "recent" | "popular" | "authority" | "combined";
  news_mode: "offline" | "online";
  search_mode: "free" | "ai" | "hybrid";
  search_depth: "turbo" | "max" | "agent";
  news_query: string;
  news_days: number;
  news_limit: number;
  use_ai: boolean;
  tools: Tool[];
}
export interface Spec extends Draft {
  estimated_cost_usd: number;
  id: string;
  version: number;
  status: string;
  created_at: string;
}
export interface Run {
  id: string;
  spec_id: string;
  spec_version: number;
  state: string;
  scheduled_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  trace_id: string;
  steps: number;
  tool_calls: number;
  cost_usd: number;
  approval_id: string | null;
  error: string | null;
}
export interface Approval {
  id: string;
  run_id: string;
  status: string;
  preview: string;
  recipient: string;
  policy_reason: string;
  content_hash: string;
  expires_at: string | null;
  used_at: string | null;
}
export interface Trace {
  run_id: string;
  spec_id: string;
  trace_id: string;
  spec_version: number;
  state: string;
  audit: { event: string; at: string }[];
  digest_preview: string | null;
  approval?: Approval | null;
  tool_calls: {
    tool: Tool;
    status: string;
    cost_usd: number;
    latency_ms: number;
  }[];
  diff: { changed: boolean; added: string[]; removed: string[] } | null;
  delivery?: {
    status: string;
    attempts: number;
    receipt?: { message_id?: string } | null;
    error?: string | null;
  } | null;
  policy?: { reason: string; allowed: boolean } | null;
}
export interface ModelProviderInfo {
  label: string;
  models: string[];
  default_model: string;
  default_version: string;
  default_base_url: string;
}
export interface ToolCompatibility {
  tool: Tool;
  label: string;
  deepseek: boolean;
  qwen: boolean;
  reason: string;
}
export interface ModelConfig {
  provider: string;
  model: string;
  version: string;
  base_url: string;
  api_key_set: boolean;
  api_key_masked: string;
  providers: Record<string, ModelProviderInfo>;
  compatibility: {
    tools: ToolCompatibility[];
    model_uses: {
      use: string;
      label: string;
      allowed: boolean;
      note: string;
    }[];
  };
}
const errors: Record<number, string> = {
  400: "请求内容有误",
  401: "请重新登录",
  403: "无权执行此操作",
  404: "记录或接口不存在，请刷新",
  409: "状态已变更或操作重复，请刷新",
  422: "请检查输入字段",
  429: "请求过于频繁，请稍后重试",
  500: "服务处理失败",
  502: "无法连接后端",
  503: "服务暂不可用",
};
export class ApiError extends Error {
  constructor(
    public code: number,
    public fields: string[],
  ) {
    super(
      [errors[code] || "请求失败", ...fields].join(" · ") + " (" + code + ")",
    );
  }
}
async function request<T>(
  path: string,
  body?: object,
  method?: "GET" | "POST" | "PUT",
): Promise<T> {
  const verb = method ?? (body ? "POST" : "GET");
  const task =
    body && (path === "runs" || path.includes("/dry-run"))
      ? crypto.randomUUID()
      : "";
  const emit = (id: string) =>
    window.dispatchEvent(new CustomEvent("af:activity", { detail: id }));
  if (task) emit(task);
  try {
    const response = await fetch("/api/" + path, {
      method: verb,
      signal: AbortSignal.timeout(
        (path === "runs" && body) || path.includes("/dry-run") ? 190000 : 30000,
      ),
      headers: {
        ...(body ? { "Content-Type": "application/json" } : {}),
        ...authHeaders(),
        ...(task ? { "X-Activity": task } : {}),
      },
      ...(body && { body: JSON.stringify(body) }),
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = data?.detail;
      throw new ApiError(
        response.status,
        Array.isArray(detail)
          ? detail.map((e) => e.loc?.slice(1).join(".") + " " + e.msg)
          : [detail].filter(Boolean),
      );
    }
    if (!data) throw new Error("响应格式异常，请检查 API 服务");
    return data;
  } finally {
    if (task) emit("");
  }
}
export function explain(error: unknown) {
  if (error instanceof DOMException && error.name === "TimeoutError")
    return "请求超时，请刷新确认操作结果。";
  if (error instanceof TypeError)
    return "本地服务暂时无法连接。请检查托盘中的 AgentForge，或重新打开程序。";
  return error instanceof Error ? error.message : "操作失败，请刷新重试。";
}

export async function downloadExport() {
  const response = await fetch("/api/system/export", {
    headers: authHeaders(),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new ApiError(
      response.status,
      data?.detail ? [String(data.detail)] : [],
    );
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "agentforge-export.json";
  anchor.click();
  URL.revokeObjectURL(url);
}
export interface Workspace {
  workspace_id: string;
  persistent: boolean;
  scheduled: boolean;
  scheduler_error: boolean;
  budget: {
    month: string;
    spent: number;
    reserved: number;
    remaining: number;
    limit: number;
    warning: boolean;
  };
}
export interface User {
  username: string;
  name: string;
  role: string;
  role_label: string;
  permissions: string[];
  dev?: boolean;
}
export interface AuthResponse {
  token: string;
  user: User;
}
export interface NotificationItem {
  id: string;
  type: string;
  level: "info" | "warning" | "error";
  title: string;
  message: string;
  run_id?: string;
  approval_id?: string;
  category?: string;
  created_at: string;
}
export interface BackupInfo {
  name: string;
  size_bytes: number;
  created_at: string;
  label: string;
}
export interface SystemOverview {
  generated_at: string;
  database: {
    status: string;
    path: string;
    size_bytes: number;
    error?: string;
  };
  scheduler: {
    enabled: boolean;
    last_tick: string | null;
    error: string | null;
    missed: boolean;
  };
  runs: {
    total: number;
    delivered: number;
    failed: number;
    awaiting_approval: number;
    by_state: Record<string, number>;
    success_rate: number | null;
  };
  budget: Workspace["budget"];
  recent_errors: {
    run_id: string;
    spec_id: string;
    spec_version: number;
    state: string;
    error: string;
    category: string;
    finished_at: string | null;
    retryable: boolean;
  }[];
  notifications: NotificationItem[];
  backups: BackupInfo[];
}
const TOKEN_KEY = "agentforge_token";
export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || "";
}
export function setToken(token: string) {
  localStorage.setItem(TOKEN_KEY, token);
}
export function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
}
function authHeaders(): Record<string, string> {
  const token = getToken();
  return token ? { "X-Auth-Token": token } : {};
}
export type Progress = {
  steps: string[];
  elapsed: number;
  cancelled: boolean;
  sealed: boolean;
};
export const api = {
  progress: (id: string, stop = false) =>
    request<Progress>(
      "progress/" + id + (stop ? "/cancel" : ""),
      stop ? {} : undefined,
    ),
  interpret: (prompt: string) =>
    request<Partial<Draft>>("specs/interpret", { prompt }),
  testModel: (config: object) =>
    request<{ ok: boolean; message: string }>("model/test", config),
  login: (username: string, password: string) =>
    request<AuthResponse>("auth/login", { username, password }),
  me: () => request<{ user: User }>("auth/me"),
  logout: () => request<{ status: string }>("auth/logout", {}),
  workspace: () => request<Workspace>("workspace"),
  schedule: (enabled: boolean) =>
    request<Workspace>("workspace/schedule", { enabled }),
  archive: (s: Spec) =>
    request<Spec>("specs/" + s.id + "/archive?version=" + s.version, {}),
  preview: (s: Spec) =>
    request<{ preview: string | null; error: string | null; cost_usd: number }>(
      "specs/" + s.id + "/dry-run?version=" + s.version,
      {},
    ),
  specs: () => request<Spec[]>("specs"),
  versions: (id: string) => request<Spec[]>("specs/" + id + "/versions"),
  draft: (prompt: string) =>
    request<Draft>("specs/draft", {
      prompt,
      news_mode: "offline",
      timezone: "Asia/Shanghai",
    }),
  save: (draft: Draft, id?: string, version?: number) =>
    request<Spec>(
      id ? "specs/" + id + "/revisions?version=" + version : "specs",
      draft,
    ),
  validate: (id: string, version: number) =>
    request<{
      valid: boolean;
      errors: string[];
      estimated_cost_usd: number;
      field_errors: Record<string, string>;
    }>("specs/" + id + "/validate?version=" + version, {}),
  publish: (s: Spec) =>
    request<Spec>("specs/" + s.id + "/publish?version=" + s.version, {}),
  schedulePreview: (cron: string) =>
    request<{ times: string[] }>(
      "system/schedule-preview?cron=" + encodeURIComponent(cron),
    ),
  run: (s: Spec, key: string) =>
    request<Run>("runs", {
      spec_id: s.id,
      spec_version: s.version,
      idempotency_key: key,
    }),
  runs: () => request<Run[]>("runs"),
  trace: (id: string) => request<Trace>("runs/" + id + "/trace"),
  approvals: () => request<Approval[]>("approvals"),
  decide: (id: string, choice: "approve" | "reject") =>
    request<Approval>("approvals/" + id + "/" + choice, {}),
  model: () => request<ModelConfig>("model"),
  saveModel: (payload: {
    provider: string;
    model: string;
    version: string;
    base_url: string;
    api_key?: string;
  }) => request<ModelConfig>("model", payload, "PUT"),
  systemOverview: () => request<SystemOverview>("system/overview"),
  backups: () => request<BackupInfo[]>("system/backups"),
  createBackup: () => request<BackupInfo>("system/backups", {}),
  restoreBackup: (name: string) =>
    request<{ status: string }>("system/restore", { name }),
  retryRun: (id: string) => request<Run>("runs/" + id + "/retry", {}),
};
