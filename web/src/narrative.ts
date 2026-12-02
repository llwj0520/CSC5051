// Turns a flat trace into rounds -> tool-call episodes -> recovery steps, plus a short Chinese story of the run.
// Used by the timeline view, the run summary and the chat workbench.
import type { TraceEvent } from "./api";
import { ACTION_ZH, ERROR_ZH, FAULT_SHORT, missingZh, noteZh, rowId, TABLE_ZH, TERMINATION_ZH, toolZh } from "./zh";

export type Write = { table: string; row: Record<string, any>; seq: number; origin: string; viaError: boolean };

export type CallEpisode = {
  key: string;
  first: TraceEvent;            // the attempt the model asked for
  steps: TraceEvent[];          // policy decisions + extra attempts (retry / verify / safe retry), in order
  obs?: TraceEvent;             // what was handed back to the model (new traces only)
  writes: Write[];
  failedFirst: boolean;
  outcome: "ok" | "recovered" | "failed" | "stopped";
  hiddenWrite: boolean;         // a call reported an error but the row was actually written
  duplicate: boolean;
  partial: boolean;
  maxSeq: number;
};

export type Round = { key: string; llm: TraceEvent; calls: CallEpisode[]; maxSeq: number };

export type Parsed = {
  start?: TraceEvent;
  rounds: Round[];
  end?: TraceEvent;
  record?: Record<string, any>;
  writes: Write[];
};

export function writeKey(table: string, r: Record<string, any>): string {
  if (table === "reimbursements") return `${table}|${r.employee_id}|${r.invoice_no}`;
  if (table === "resource_bookings") return `${table}|${r.resource_id}|${r.booking_date}|${r.slot}`;
  if (table === "notification_outbox") return `${table}|${r.recipient_email}|${r.ref_record_id}|${r.subject}`;
  return `${table}|${JSON.stringify(r)}`;
}

function addedRows(ev: TraceEvent): Write[] {
  const out: Write[] = [];
  for (const [table, d] of Object.entries(ev.db_diff || {}) as [string, any][])
    for (const row of d.added || []) out.push({ table, row, seq: ev.seq, origin: ev.origin, viaError: !ev.ok });
  return out;
}

export function parseTrace(events: TraceEvent[], upToSeq = Infinity): Parsed {
  const p: Parsed = { rounds: [], writes: [] };
  let round: Round | null = null;
  let call: CallEpisode | null = null;
  const close = () => {
    if (!call) return;
    finishCall(call);
    call = null;
  };
  for (const ev of events) {
    if (ev.seq > upToSeq) break;
    switch (ev.type) {
      case "run_start":
        p.start = ev;
        break;
      case "llm_call":
        close();
        round = { key: `r${ev.seq}`, llm: ev, calls: [], maxSeq: ev.seq };
        p.rounds.push(round);
        break;
      case "tool_attempt":
        if (ev.origin === "model" || !call) {
          close();
          call = { key: `c${ev.seq}`, first: ev, steps: [], writes: [], failedFirst: !ev.ok, outcome: "ok",
            hiddenWrite: false, duplicate: false, partial: false, maxSeq: ev.seq };
          if (!round) {
            round = { key: `r${ev.seq}`, llm: ev, calls: [], maxSeq: ev.seq };
            p.rounds.push(round);
          }
          round.calls.push(call);
        } else {
          call.steps.push(ev);
        }
        call.writes.push(...addedRows(ev));
        p.writes.push(...addedRows(ev));
        call.maxSeq = ev.seq;
        break;
      case "policy_decision":
        if (call) {
          call.steps.push(ev);
          call.maxSeq = ev.seq;
        }
        break;
      case "observation":
        if (call) {
          call.obs = ev;
          call.maxSeq = ev.seq;
        }
        close();
        break;
      case "terminate":
        close();
        p.end = ev;
        break;
      case "run_end":
        p.record = ev.record;
        break;
    }
    if (round) round.maxSeq = Math.max(round.maxSeq, ev.seq);
  }
  close();
  // duplicates are judged over the whole run, not one call
  const counts = new Map<string, number>();
  for (const w of p.writes) counts.set(writeKey(w.table, w.row), (counts.get(writeKey(w.table, w.row)) ?? 0) + 1);
  for (const r of p.rounds)
    for (const c of r.calls) c.duplicate = c.writes.some((w) => (counts.get(writeKey(w.table, w.row)) ?? 0) > 1);
  return p;
}

function finishCall(c: CallEpisode) {
  const attempts = [c.first, ...c.steps.filter((s) => s.type === "tool_attempt")];
  const last = attempts[attempts.length - 1];
  c.hiddenWrite = attempts.some((a) => !a.ok && Object.values(a.db_diff || {}).some((d: any) => d.added?.length));
  c.partial = c.writes.some((w) => w.row.status === "PARTIAL");
  const stopped = c.steps.some((s) => s.type === "policy_decision" && (s.action === "fail_fast" || s.action === "abort"))
    || c.obs?.content?.terminated;
  const obsOk = c.obs ? c.obs.content?.ok !== false : last.ok;
  if (stopped) c.outcome = "stopped";
  else if (!obsOk) c.outcome = "failed";
  else if (c.failedFirst) c.outcome = "recovered";
  else c.outcome = "ok";
}

export function faultOf(ev: TraceEvent): string {
  return ev.injected_fault ? FAULT_SHORT[ev.injected_fault] ?? ev.injected_fault : ERROR_ZH[ev.error?.error_type] ?? ev.error?.error_type ?? "报错";
}

/** One sentence per thing that went wrong, then how the run ended. */
export function story(p: Parsed): { lines: string[]; verdict?: { ok: boolean; text: string; reasons: string[] } } {
  const lines: string[] = [];
  p.rounds.forEach((r, ri) => {
    for (const c of r.calls) {
      if (!c.failedFirst) continue;
      const tool = toolZh(c.first.tool);
      const id = c.first.db_diff ? Object.values(c.first.db_diff).flatMap((d: any) => d.added || []).map(rowId).filter(Boolean)[0] : "";
      let s = `第 ${ri + 1} 轮「${tool}」遇到${c.first.injected_fault ? "注入的" : ""}「${faultOf(c.first)}」`;
      if (c.hiddenWrite) s += `——数据库里其实已经写入了 ${id || "记录"}${c.partial ? "（但只写了一半）" : ""}，调用方却只看到报错`;
      s += "。";
      const acts = c.steps.filter((x) => x.type === "policy_decision").map((x) => x.action as string);
      const retries = c.steps.filter((x) => x.type === "tool_attempt" && x.origin !== "verify");
      const extraIds = c.writes.filter((w) => w.seq !== c.first.seq).map((w) => rowId(w.row));
      const rec = c.steps.find((x) => x.type === "policy_decision" && x.action === "reconcile")?.record;
      if (acts.includes("reconcile")) s += `策略先查账，确认 ${rec ? rowId(rec) : "记录"} 已经存在，没有重复提交。`;
      else if (acts.includes("verify") && acts.includes("safe_retry")) s += "策略先查账，确认没有写入后才安全重试。";
      else if (acts.includes("fail_fast")) {
        const ff = c.steps.find((x) => x.action === "fail_fast");
        s += `策略止损：${ff?.reason ?? "停止执行"}。`;
      } else if (acts.includes("abort")) s += "B0 不做任何恢复，直接放弃。";
      else if (retries.length) {
        s += `策略原参重试了 ${retries.length} 次`;
        if (c.duplicate && extraIds.length) s += `，结果又写入了 ${extraIds.join("、")}，造成重复`;
        s += "。";
      } else if (c.obs?.content?.error_type) s += "报错被整理成带错误类型和修复提示的格式交回模型，由模型自己决定下一步。";
      else s += "报错原样交回模型，由模型自己决定下一步。";
      // did the model check by itself in a later round?
      const later = p.rounds.slice(ri + 1).flatMap((x) => x.calls).find((x) => x.first.tool === "query_operation_records");
      if (later && !acts.includes("verify")) s += "之后模型自己调用了「查已有操作记录」来核实。";
      lines.push(s);
    }
  });
  const unasked = p.writes.filter((w) => w.table === "notification_outbox");
  const rec = p.record;
  if (!rec) return { lines };
  if (rec.judged === false) {
    return { lines, verdict: { ok: true, text: `自由对话（不判分）· ${TERMINATION_ZH[rec.termination] ?? rec.termination}`, reasons: [] } };
  }
  const reasons: string[] = [];
  if (rec.duplicate_action) reasons.push(`重复写入 ${rec.duplicate_count ?? ""} 次`);
  if (rec.extra_charge > 0) reasons.push(`多扣了 ¥${rec.extra_charge}`);
  if (rec.unintended_write) reasons.push(unasked.length ? "做了任务没要求的写入（如多发了通知）" : "做了任务没要求的写入");
  if (rec.partial_dirty) reasons.push("留下了写了一半的脏数据");
  for (const m of rec.missing_writes ?? []) reasons.push(missingZh(m));
  if (rec.success === false && !reasons.length) {
    if (rec.termination !== "COMPLETED") reasons.push(TERMINATION_ZH[rec.termination] ?? rec.termination);
    else if (rec.answer_correct === false) reasons.push("最终回复缺少关键事实（金额 / 编号）");
  }
  for (const n of rec.notes ?? []) {
    const z = noteZh(n);
    if (!reasons.includes(z) && !/被写入了|多出/.test(z)) reasons.push(z);
  }
  return {
    lines,
    verdict: { ok: !!rec.success, text: rec.success ? "判定成功" : "判定失败", reasons },
  };
}

export function tableZh(t: string) {
  return TABLE_ZH[t] ?? t;
}

export function actionZh(a: string) {
  return ACTION_ZH[a] ?? a;
}
