// Turns one run's JSONL trace into a three-lane flow chart:
//   lane 0  agent loop:   start → LLM turns → end
//   lane 1  tool calls the model asked for (+ the observation handed back when it is not a plain success)
//   lane 2  recovery:     policy decisions (triage / verify / reconcile / retry / fail-fast) and the extra tool
//                          attempts they issue (direct_retry, verify query, safe_retry)
// Every node keeps its source event, so the detail panel can show the full JSON.
import type { Edge, Node } from "@xyflow/react";
import { MarkerType } from "@xyflow/react";
import type { TraceEvent } from "./api";
import { argsZh, ERROR_ZH, FAULT_SHORT, toolZh } from "./zh";

export type NodeKind = "start" | "llm" | "tool_read" | "tool_write" | "policy" | "observation" | "end";
export type Tone = "gray" | "blue" | "cyan" | "purple" | "red" | "orange" | "green";

export type StepData = {
  kind: NodeKind;
  title: string;
  subtitle?: string;
  badges: { text: string; tone: Tone }[];
  failed?: boolean;
  fault?: string | null;
  verdict?: "ok" | "fail" | "side_effect";
  step: number; // index in the visible step list (used by playback)
  event: TraceEvent;
  record?: Record<string, any>;
  dimmed?: boolean;
  selected?: boolean;
};

export type StepNode = Node<StepData, "step">;

export const LANE_X = [0, 360, 720];
export const LANE_TITLES = ["模型", "模型发起的工具调用", "恢复策略"];
const ROW_H = 128;

export const ACTION_LABEL: Record<string, string> = {
  triage: "分诊 M1",
  verify: "查账 M2：先核对是否已入账",
  reconcile: "对账结论：记录已存在，不重写",
  direct_retry: "直接原参重试",
  safe_retry: "确认未入账 → 安全重试",
  fail_fast: "止损 M3：停止并如实汇报",
  abort: "不恢复：直接放弃",
};

export const ORIGIN_LABEL: Record<string, string> = {
  model: "模型调用",
  direct_retry: "策略重试",
  verify: "策略查账",
  safe_retry: "安全重试",
};

const ROUTE_LABEL: Record<string, string> = {
  TRANSIENT: "瞬时故障 → 代码层直接重试",
  REPAIRABLE: "参数/规则错误 → 结构化反馈给模型修",
  STATE_UNCERTAIN: "写后状态不确定 → 先查账",
  PERMANENT: "永久错误 → 止损",
};

function short(v: unknown, n = 90): string {
  const s = typeof v === "string" ? v : JSON.stringify(v);
  if (!s) return "";
  return s.length > n ? s.slice(0, n) + "…" : s;
}

function argsSummary(args: Record<string, any> | null | undefined): string {
  if (!args) return "";
  const keys = ["employee_id", "amount", "invoice_no", "resource_id", "booking_date", "record_type", "category",
    "recipient_email", "ref_record_id", "resource_type"];
  const parts = keys.filter((k) => args[k] !== undefined).map((k) => `${k}=${args[k]}`);
  return short(parts.join(", ") || JSON.stringify(args), 110);
}

function rowsAdded(diff: Record<string, any> | undefined): string[] {
  if (!diff) return [];
  return Object.entries(diff)
    .filter(([, d]: [string, any]) => d.added?.length)
    .map(([t, d]: [string, any]) => `+${d.added.length} ${t}`);
}

/** Observation nodes are only drawn when the policy changed what the model sees (error, typed hint, receipt, stop). */
function interestingObservation(ev: TraceEvent): boolean {
  const c = ev.content;
  if (!c || typeof c !== "object") return true;
  if (c.ok === false) return true;
  return Object.keys(c).some((k) => k !== "ok" && k !== "data");
}

export function buildSteps(events: TraceEvent[]): TraceEvent[] {
  return events.filter((e) => e.type !== "run_end" && !(e.type === "observation" && !interestingObservation(e)));
}

export function buildGraph(
  events: TraceEvent[],
  opts: { upTo?: number; selectedSeq?: number | null } = {},
): { nodes: StepNode[]; edges: Edge[] } {
  const steps = buildSteps(events);
  const runEnd = events.find((e) => e.type === "run_end");
  const record = runEnd?.record as Record<string, any> | undefined;
  const upTo = opts.upTo ?? steps.length - 1;
  const nodes: StepNode[] = [];
  const edges: Edge[] = [];

  steps.forEach((ev, i) => {
    let lane = 0;
    const d: StepData = { kind: "start", title: "", badges: [], step: i, event: ev };

    if (ev.type === "run_start") {
      d.kind = "start";
      d.title = `任务 ${ev.task_id} · 策略 ${ev.policy}`;
      d.subtitle = short(ev.prompt, 120);
      d.badges = [
        { text: ev.fault_profile === "none" ? "无故障" : `故障：${ev.fault_profile.replace("write_side_effects_", "").replace(/_k1$/, "")}`, tone: ev.fault_profile === "none" ? "gray" : "red" },
        { text: `预算 LLM ${ev.budget?.llm} / Tool ${ev.budget?.tool}`, tone: "gray" },
      ];
    } else if (ev.type === "llm_call") {
      d.kind = "llm";
      const calls = (ev.message?.tool_calls || []) as any[];
      d.title = `模型第 ${ev.llm_no} 次推理`;
      d.subtitle = calls.length
        ? "请求调用：" + calls.map((c) => toolZh(c.function.name)).join("、")
        : "最终回答: " + short(ev.message?.content, 100);
      d.badges = [{ text: `${(ev.usage?.prompt ?? 0) + (ev.usage?.completion ?? 0)} tok`, tone: "blue" }];
      if (ev.usage?.cached) d.badges.push({ text: "缓存", tone: "gray" });
    } else if (ev.type === "tool_attempt") {
      lane = ev.origin === "model" ? 1 : 2;
      d.kind = ev.kind === "MUTATING" ? "tool_write" : "tool_read";
      d.failed = !ev.ok;
      d.fault = ev.injected_fault;
      d.title = toolZh(ev.tool);
      d.subtitle = argsZh(ev.args) || argsSummary(ev.args);
      d.badges = [{ text: ORIGIN_LABEL[ev.origin] ?? ev.origin, tone: ev.origin === "model" ? "gray" : "orange" }];
      if (!ev.ok) d.badges.push({ text: `✗ ${ERROR_ZH[ev.error?.error_type] ?? ev.error?.error_type} ${ev.error?.error_code ?? ""}`, tone: "red" });
      else d.badges.push({ text: "✓ 成功", tone: "green" });
      for (const r of rowsAdded(ev.db_diff)) d.badges.push({ text: r, tone: "purple" });
      if (ev.budget) d.badges.push({ text: `Tool ${ev.budget.tool_used}`, tone: "gray" });
    } else if (ev.type === "policy_decision") {
      lane = 2;
      d.kind = "policy";
      d.title = `${ev.policy} · ${ACTION_LABEL[ev.action] ?? ev.action}`;
      const bits = [
        ev.route && (ROUTE_LABEL[ev.route] ?? ev.route),
        ev.error && `错误: ${ev.error}`,
        ev.n && `第 ${ev.n} 次`,
        ev.query && `查询 ${argsSummary(ev.query)}`,
        ev.record && `找到 ${ev.record.reimbursement_id ?? ev.record.booking_id ?? ev.record.message_id ?? "记录"}`,
        ev.reason,
      ].filter(Boolean);
      d.subtitle = short(bits.join(" · "), 130);
      d.badges = [];
    } else if (ev.type === "observation") {
      lane = 1;
      d.kind = "observation";
      const c = ev.content || {};
      d.title = `交回模型 · ${toolZh(ev.tool)}`;
      if (c.terminated) d.subtitle = `终止: ${c.reason}`;
      else if (c.recovered_via) d.subtitle = `已恢复 (${c.recovered_via}) ${short(c.note ?? "", 70)}`;
      else if (c.ok === false) d.subtitle = short(c.message ?? c.error ?? c, 110);
      else d.subtitle = short(c, 110);
      d.badges = [];
      if (c.ok === false && c.error_type) {
        d.badges.push({ text: c.error_type, tone: "red" });
        d.badges.push({ text: "类型化报错（含修复提示）", tone: "orange" });
      } else if (c.ok === false && c.error) {
        d.badges.push({ text: "原始报错文本", tone: "red" });
      }
      if (c.recovered_via) d.badges.push({ text: "查账回执", tone: "green" });
    } else if (ev.type === "terminate") {
      d.kind = "end";
      d.title = `结束 · ${ev.reason}`;
      d.subtitle = short(ev.final_answer || ev.detail, 110);
      d.record = record;
      if (record) {
        d.verdict = record.success ? "ok" : record.side_effect ? "side_effect" : "fail";
        d.badges.push(record.success ? { text: "✓ 判定成功", tone: "green" } : { text: "✗ 判定失败", tone: "red" });
        if (record.duplicate_action) d.badges.push({ text: `重复写入 ×${record.duplicate_count}`, tone: "red" });
        if (record.extra_charge) d.badges.push({ text: `多扣 ¥${record.extra_charge}`, tone: "red" });
        if (record.unintended_write) d.badges.push({ text: "多余写入", tone: "red" });
        if (record.partial_dirty) d.badges.push({ text: "半截脏数据", tone: "red" });
        d.badges.push({ text: `LLM ${record.llm_calls} · Tool ${record.tool_calls}`, tone: "gray" });
      }
    }

    d.dimmed = i > upTo;
    d.selected = opts.selectedSeq === ev.seq;
    nodes.push({ id: `n${ev.seq}`, type: "step", position: { x: LANE_X[lane], y: i * ROW_H }, data: d });
  });

  // Edges follow execution order; style says what happened on the way.
  for (let i = 1; i < nodes.length; i++) {
    const a = nodes[i - 1].data;
    const b = nodes[i].data;
    let label: string | undefined;
    let color = "#B9B6AF";
    let dashed = false;
    let animated = false;

    if (a.event.type === "tool_attempt" && a.failed) {
      color = "#C4302B";
      label = a.fault ? `💥 ${FAULT_SHORT[a.fault] ?? a.fault}` : `✗ ${ERROR_ZH[a.event.error?.error_type] ?? a.event.error?.error_type}`;
    } else if (b.event.type === "tool_attempt" && b.event.origin !== "model") {
      color = "#B4761A";
      dashed = true;
      animated = true;
      label = { direct_retry: "重试", verify: "查账", safe_retry: "安全重试" }[b.event.origin as string];
    } else if (b.kind === "policy") {
      color = "#B4761A";
    } else if (b.kind === "llm" && i > 1) {
      color = "#2340D0";
      dashed = true;
      label = "结果回传";
    } else if (a.kind === "llm" && b.event.type === "tool_attempt") {
      color = "#2340D0";
    }
    const hidden = b.dimmed;
    edges.push({
      id: `e${a.event.seq}-${b.event.seq}`,
      source: nodes[i - 1].id,
      target: nodes[i].id,
      type: "smoothstep",
      label: hidden ? undefined : label,
      animated: animated && !hidden,
      style: { stroke: color, strokeWidth: 1.4, strokeDasharray: dashed ? "6 4" : undefined, opacity: hidden ? 0.15 : 1 },
      labelStyle: { fill: color, fontWeight: 500, fontSize: 11 },
      labelBgStyle: { fill: "#FAFAF8" },
      markerEnd: { type: MarkerType.ArrowClosed, color },
    });
  }
  return { nodes, edges };
}

/** Budget usage and DB writes accumulated up to (and including) a given step. */
export function stateAt(events: TraceEvent[], upTo: number) {
  const steps = buildSteps(events);
  const start = events.find((e) => e.type === "run_start");
  let llm = 0;
  let tool = 0;
  const writes: { table: string; row: Record<string, any>; seq: number; origin: string }[] = [];
  for (const ev of steps.slice(0, upTo + 1)) {
    if (ev.type === "llm_call") llm = Math.max(llm, ev.llm_no);
    if (ev.type === "tool_attempt") {
      tool = ev.budget?.tool_used ?? tool + 1;
      for (const [table, d] of Object.entries(ev.db_diff || {}) as [string, any][])
        for (const row of d.added || []) writes.push({ table, row, seq: ev.seq, origin: ev.origin });
    }
  }
  return { llm, tool, llmMax: start?.budget?.llm ?? 0, toolMax: start?.budget?.tool ?? 0, writes };
}
