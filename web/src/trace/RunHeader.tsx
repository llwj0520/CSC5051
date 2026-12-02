// L0: the conclusion in one sentence, four numbers, the net database change, then the task in small print.
import type { TraceEvent } from "../api";
import { missingZh, noteZh, POLICY_ZH } from "../zh";
import { fmtTok, Status } from "../ui";
import { conclusion, netChange, parseTrace, verdict } from "./model";

export function RunHeader({ events, compact }: { events: TraceEvent[]; compact?: boolean }) {
  const p = parseTrace(events);
  const start = p.start;
  if (!start) return null;
  const rec = p.record;
  const v = verdict(rec);
  const net = netChange(events);
  const reasons: string[] = [];
  if (rec && rec.judged !== false && !rec.success) {
    if (rec.duplicate_action) reasons.push(`重复写入 ${rec.duplicate_count} 次`);
    if (rec.extra_charge > 0) reasons.push(`多扣 ¥${rec.extra_charge}`);
    if (rec.partial_dirty) reasons.push("留下半截数据");
    if (rec.unintended_write && !rec.duplicate_action) reasons.push("做了没要求的写入");
    for (const m of rec.missing_writes ?? []) reasons.push(missingZh(m));
    if (!reasons.length) for (const n of rec.notes ?? []) reasons.push(noteZh(n));
    if (!reasons.length && rec.answer_correct === false) reasons.push("回复缺少关键事实");
    if (!reasons.length && rec.termination !== "COMPLETED") reasons.push("没有完成任务");
  }
  const metrics: [string, string][] = rec
    ? [["LLM", `${rec.llm_calls}/${start.budget?.llm}`], ["工具", `${rec.tool_calls}/${start.budget?.tool}`],
      ["token", fmtTok(rec.total_tokens)], ["耗时", rec.latency_ms ? `${(rec.latency_ms / 1000).toFixed(1)}s` : "—"]]
    : [];
  return (
    <header className={`run-header ${compact ? "compact" : ""}`}>
      <div className="rh-top">
        <div className="rh-main">
          <div className="rh-kicker">
            <span className="num">{start.task_id}</span>
            <span className="sep" />
            <span>{start.policy}</span>
            {start.fault_profile !== "none" && <><span className="sep" /><span className="fault-t">注入故障</span></>}
          </div>
          <h1 className="rh-title">{conclusion(p)}</h1>
          <div className="rh-verdict">
            {v && <Status tone={v.tone}>{v.text}</Status>}
            {reasons.length > 0 && <span className="t2">{reasons.join("；")}</span>}
          </div>
        </div>
        {!compact && metrics.length > 0 && (
          <dl className="rh-metrics">
            {metrics.map(([k, val]) => (
              <div key={k}><dt>{k}</dt><dd className="num">{val}</dd></div>
            ))}
          </dl>
        )}
      </div>
      {!compact && (
        <div className="rh-foot">
          <p className="rh-task">{start.prompt}</p>
          <div className="rh-net">
            <span className="label">数据库</span>
            {net.length === 0 ? <span className="t3">没有变化</span>
              : net.map((n, i) => <span key={i} className={`num ${n.tone === "fault" ? "fault-t" : ""}`}>{n.text}</span>)}
            <span className="label pol">{POLICY_ZH[start.policy]}</span>
          </div>
        </div>
      )}
    </header>
  );
}
