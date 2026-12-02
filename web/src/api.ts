// Typed access to the FastAPI backend (src/api/server.py).

export type TraceEvent = {
  seq: number;
  t_ms: number;
  run_id: string;
  type: "run_start" | "llm_call" | "tool_attempt" | "policy_decision" | "observation" | "terminate" | "run_end" | string;
  [key: string]: any;
};

export type RunRecord = {
  run_id: string;
  experiment: string;
  task_id: string;
  tier: number;
  policy: string;
  fault_profile: string;
  seed: number;
  termination: string;
  success: boolean;
  duplicate_action: boolean;
  unintended_write: boolean;
  partial_dirty: boolean;
  side_effect: boolean;
  extra_charge: number;
  notes: string[];
  llm_calls: number;
  tool_calls: number;
  total_tokens: number;
  faults_injected: string[];
  final_answer: string;
  [key: string]: any;
};

export type Experiment = { name: string; n_runs: number; mock: boolean; has_summary: boolean; mtime: number };
export type Task = { task_id: string; tier: number; prompt: string; has_write: boolean; must_refuse: boolean };
export type Meta = {
  policies: string[];
  faults: { name: string; applies_to: string }[];
  tools: { name: string; kind: string }[];
  budget: { llm: number; tool: number };
  model?: { name: string; host: string; has_key: boolean };
};

async function get<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

export const api = {
  meta: () => get<Meta>("/api/meta"),
  tasks: () => get<Task[]>("/api/tasks"),
  experiments: () => get<Experiment[]>("/api/experiments"),
  runs: (exp: string) => get<RunRecord[]>(`/api/experiments/${exp}/runs`),
  summary: (exp: string) => get<Record<string, string>[]>(`/api/experiments/${exp}/summary`),
  trace: (exp: string, runId: string) => get<TraceEvent[]>(`/api/experiments/${exp}/traces/${runId}`),
  async startPlayground(body: unknown): Promise<{ run_id: string; experiment: string }> {
    const r = await fetch("/api/playground", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
    return r.json();
  },
};

// ------------------------------------------------------------------ chat workbench
export type ChatSessionSummary = { session_id: string; title: string; created: number; n_turns: number; busy: boolean };
export type ChatTurnData = {
  turn_id: string; text: string; policy: string; mode: string; faults: any[];
  record: Record<string, any> | null; error: string | null; events: TraceEvent[];
};
export type ChatDb = { tables: Record<string, Record<string, any>[]>; changed: Record<string, { added: any[]; removed: any[]; changed: any[] }> };

async function send<T>(method: string, url: string, body?: unknown): Promise<T> {
  const r = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) {
    let msg = await r.text();
    try { msg = JSON.parse(msg).detail ?? msg; } catch { /* plain text */ }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r.json();
}

export const chatApi = {
  sessions: () => get<ChatSessionSummary[]>("/api/chat/sessions"),
  create: () => send<ChatSessionSummary>("POST", "/api/chat/sessions"),
  remove: (sid: string) => send<{ ok: boolean }>("DELETE", `/api/chat/sessions/${sid}`),
  get: (sid: string) => get<ChatSessionSummary & { turns: ChatTurnData[] }>(`/api/chat/sessions/${sid}`),
  db: (sid: string) => get<ChatDb>(`/api/chat/sessions/${sid}/db`),
  turn: (sid: string, body: unknown) => send<{ turn_id: string; judged_task: string | null }>("POST", `/api/chat/sessions/${sid}/turns`, body),
};
