// View-model helpers on top of narrative.parseTrace: one-line conclusions, round titles, strip marks, DB net change.
import type { TraceEvent } from "../api";
import { faultOf, parseTrace, writeKey } from "../narrative";
import type { CallEpisode, Parsed, Round } from "../narrative";
import type { Tone } from "../ui";
import { rowId, TABLE_ZH, TERMINATION_ZH, toolZh } from "../zh";

export { parseTrace };
export type { CallEpisode, Parsed, Round };

export const isFinalRound = (r: Round) => r.llm.type === "llm_call" && !(r.llm.message?.tool_calls?.length);

export function callStatus(c: CallEpisode): { tone: Tone; text: string } {
  if (!c.failedFirst && c.outcome === "ok") return { tone: "muted", text: "成功" };
  const f = faultOf(c.first);
  if (c.outcome === "recovered") return { tone: c.duplicate ? "fault" : "recover", text: c.duplicate ? `${f} → 重试后重复写入` : `${f} → 已恢复` };
  if (c.outcome === "stopped") return { tone: "fault", text: `${f} → 止损` };
  return { tone: "fault", text: `${f} → 交回模型` };
}

export function roundInfo(r: Round, i: number) {
  const tools = r.calls.map((c) => toolZh(c.first.tool));
  const uniq = [...new Set(tools)];
  const bad = r.calls.find((c) => c.failedFirst);
  const status = bad ? callStatus(bad) : null;
  return {
    index: i + 1,
    title: uniq.length ? uniq.join(" · ") : isFinalRound(r) ? "给出回复" : "思考",
    status,
    hasFault: !!bad,
  };
}

function policyMove(c: CallEpisode): string {
  const acts = c.steps.filter((s) => s.type === "policy_decision").map((s) => s.action as string);
  const policy = c.steps.find((s) => s.type === "policy_decision")?.policy ?? "";
  if (acts.includes("reconcile")) return `${policy} 查账确认已入账，没有重复提交`;
  if (acts.includes("safe_retry")) return `${policy} 查账确认没写入后才安全重试`;
  if (acts.includes("fail_fast")) return `${policy} 主动止损`;
  if (acts.includes("abort")) return `${policy} 直接放弃`;
  if (acts.includes("direct_retry")) return c.duplicate ? `${policy} 原参重试，又写入一笔，造成重复扣款` : `${policy} 原参重试后成功`;
  if (c.obs?.content?.error_type) return "报错带着类型和修复提示交回模型";
  return "报错原样交回模型";
}

/** One sentence for the run header. */
export function conclusion(p: Parsed): string {
  const calls = p.rounds.flatMap((r) => r.calls);
  const bad = calls.filter((c) => c.failedFirst);
  const end = p.end;
  if (!bad.length) {
    const writes = p.writes.length;
    if (!end) return "运行中";
    if (end.reason !== "COMPLETED") return TERMINATION_ZH[end.reason] ?? end.reason;
    return writes ? `无故障，${p.rounds.length} 轮推理后完成，写入 ${writes} 条记录` : `无故障，${p.rounds.length} 轮推理后完成，没有写入`;
  }
  const c = bad[0];
  let s = `${faultOf(c.first)}后，${policyMove(c)}`;
  const later = calls.slice(calls.indexOf(c) + 1).find((x) => x.first.tool === "query_operation_records");
  if (later && !c.steps.some((x) => x.action === "verify")) s += "；随后模型自己查账核实";
  if (bad.length > 1) s += `（共 ${bad.length} 次故障）`;
  return s;
}

export function verdict(rec?: Record<string, any>): { tone: Tone; text: string } | null {
  if (!rec) return null;
  if (rec.judged === false) return { tone: "muted", text: "自由对话 · 不判分" };
  return rec.success ? { tone: "ok", text: "判定成功" } : { tone: "fault", text: "判定失败" };
}

export type NetChange = { text: string; tone: Tone }[];

/** "+2 报销单（1 条重复）· CC-FIN −640" */
export function netChange(events: TraceEvent[]): NetChange {
  const end = events.find((e) => e.type === "run_end");
  const diff = end?.db_diff ?? {};
  const out: NetChange = [];
  for (const t of ["reimbursements", "resource_bookings", "notification_outbox"]) {
    const added: any[] = diff[t]?.added ?? [];
    if (!added.length) continue;
    const keys = new Map<string, number>();
    added.forEach((r) => keys.set(writeKey(t, r), (keys.get(writeKey(t, r)) ?? 0) + 1));
    const dups = [...keys.values()].reduce((a, n) => a + (n - 1), 0);
    const partial = added.filter((r) => r.status === "PARTIAL").length;
    let text = `+${added.length} ${TABLE_ZH[t]}`;
    if (dups) text += `（${dups} 条重复）`;
    if (partial) text += `（${partial} 条只写了一半）`;
    out.push({ text, tone: dups || partial ? "fault" : "muted" });
  }
  for (const c of diff.department_budgets?.changed ?? []) {
    const d = c.after.available_budget - c.before.available_budget;
    out.push({ text: `${c.after.cost_center} ${d > 0 ? "+" : "−"}${Math.abs(d).toFixed(0)}`, tone: "muted" });
  }
  return out;
}

export type Mark = { seq: number; kind: "llm" | "read" | "write" | "fault" | "recover" | "end"; tone?: Tone; label: string; round: number };

/** Every visible event as a mark on the process strip. */
export function stripMarks(p: Parsed): Mark[] {
  const marks: Mark[] = [];
  p.rounds.forEach((r, ri) => {
    if (r.llm.type === "llm_call") marks.push({ seq: r.llm.seq, kind: "llm", round: ri, label: `第 ${ri + 1} 轮 · 模型推理` });
    for (const c of r.calls) {
      marks.push({
        seq: c.first.seq, round: ri, kind: c.failedFirst ? "fault" : c.first.kind === "MUTATING" ? "write" : "read",
        label: `${toolZh(c.first.tool)}${c.failedFirst ? ` · ${faultOf(c.first)}` : ""}`,
      });
      for (const s of c.steps) {
        const label = s.type === "policy_decision" ? `${s.policy} · ${s.action}` : `${toolZh(s.tool)}（${s.origin}）`;
        marks.push({ seq: s.seq, round: ri, kind: s.type === "tool_attempt" && !s.ok ? "fault" : "recover", label });
      }
    }
  });
  if (p.end) {
    const ok = p.record ? (p.record.judged === false ? p.end.reason === "COMPLETED" : !!p.record.success) : p.end.reason === "COMPLETED";
    marks.push({ seq: p.end.seq, round: p.rounds.length, kind: "end", tone: ok ? "ok" : "fault", label: TERMINATION_ZH[p.end.reason] ?? p.end.reason });
  }
  return marks;
}

export function writtenIds(c: CallEpisode) {
  return c.writes.map((w) => ({ id: rowId(w.row), partial: w.row.status === "PARTIAL", origin: w.origin, viaError: w.viaError }));
}
