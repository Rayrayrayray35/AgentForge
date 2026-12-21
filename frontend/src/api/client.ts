export type ToolName =
  | "search_web"
  | "fetch_page"
  | "read_feed"
  | "parse_document"
  | "diff_snapshot"
  | "send_digest";

export type SpecDraft = {
  name: string;
  prompt: string;
  schedule: string;
  tools: ToolName[];
  autonomy_level: number;
  owner_id: string;
};

const API_BASE = import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
  return (await response.json()) as T;
}

export const api = {
  health: () => request<{ status: string }>("/health"),
  listSpecs: () => request<unknown[]>("/api/specs"),
  draftSpec: (prompt: string) =>
    request<SpecDraft>("/api/specs/draft", { method: "POST", body: JSON.stringify({ prompt }) }),
  validateSpec: (id: string) =>
    request<{ valid: boolean; errors: string[] }>(`/api/specs/${id}/validate`, { method: "POST" }),
  listRuns: () => request<unknown[]>("/api/runs"),
  listApprovals: () => request<unknown[]>("/api/approvals"),
};
