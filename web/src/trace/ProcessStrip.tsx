// L1: the whole run as one horizontal band. One segment per model round, one tick per step:
// grey = normal call, red = fault, amber = recovery step, final dot = outcome. Below: LLM / tool budget usage.
import { useMemo, useState } from "react";
import type { TraceEvent } from "../api";
import { parseTrace, stripMarks } from "./model";
import type { Mark } from "./model";

const COLOR: Record<Mark["kind"], string> = {
  llm: "var(--accent)", read: "var(--text-3)", write: "var(--text-1)", fault: "var(--fault)",
  recover: "var(--recover)", end: "var(--ok)",
};

export function ProcessStrip({ events, onPick, activeSeq }: { events: TraceEvent[]; onPick?: (seq: number) => void; activeSeq?: number | null }) {
  const p = useMemo(() => parseTrace(events), [events]);
  const marks = useMemo(() => stripMarks(p), [p]);
  const [hover, setHover] = useState<Mark | null>(null);
  const start = p.start;
  if (!marks.length || !start) return null;

  const n = marks.length;
  const W = 1000;
  const x = (i: number) => 12 + (i / Math.max(1, n - 1)) * (W - 24);
  const rounds = [...new Set(marks.map((m) => m.round))];
  const budgetL = start.budget?.llm ?? 1;
  const budgetT = start.budget?.tool ?? 1;
  let llm = 0;
  let tool = 0;
  const usage = marks.map((m) => {
    const ev = events.find((e) => e.seq === m.seq);
    if (ev?.type === "llm_call") llm = ev.llm_no;
    if (ev?.type === "tool_attempt") tool = ev.budget?.tool_used ?? tool + 1;
    return { llm, tool };
  });
  const line = (k: "llm" | "tool", max: number, y0: number) =>
    usage.map((u, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${(y0 - (u[k] / max) * 14).toFixed(1)}`).join(" ");

  return (
    <div className="strip">
      <svg viewBox={`0 0 ${W} 74`} preserveAspectRatio="none" className="strip-svg" onMouseLeave={() => setHover(null)}>
        {rounds.map((r) => {
          const idx = marks.map((m, i) => (m.round === r ? i : -1)).filter((i) => i >= 0);
          const a = x(idx[0]) - 6;
          const b = x(idx[idx.length - 1]) + 6;
          const bad = marks.some((m) => m.round === r && m.kind === "fault");
          return <rect key={r} x={a} y={10} width={Math.max(4, b - a)} height={22} rx={4}
            fill={bad ? "var(--fault-soft)" : "var(--sunken)"} />;
        })}
        <line x1={x(0)} x2={x(n - 1)} y1={21} y2={21} stroke="var(--line-strong)" strokeWidth={1} />
        {marks.map((m, i) => {
          const big = m.kind === "fault" || m.kind === "end";
          const active = activeSeq === m.seq;
          return (
            <g key={m.seq} onMouseEnter={() => setHover(m)} onClick={() => onPick?.(m.seq)} style={{ cursor: "pointer" }}>
              <rect x={x(i) - 8} y={4} width={16} height={34} fill="transparent" />
              {m.kind === "llm"
                ? <rect x={x(i) - 1} y={13} width={2} height={16} fill={COLOR.llm} opacity={0.55} />
                : <circle cx={x(i)} cy={21} r={big ? 5 : 3.5} fill={m.kind === "end" ? (m.tone === "fault" ? "var(--fault)" : "var(--ok)") : COLOR[m.kind]}
                    stroke={active ? "var(--accent)" : "none"} strokeWidth={2} />}
            </g>
          );
        })}
        <path d={line("llm", budgetL, 66)} fill="none" stroke="var(--accent)" strokeWidth={1.2} opacity={0.7} />
        <path d={line("tool", budgetT, 66)} fill="none" stroke="var(--text-2)" strokeWidth={1.2} strokeDasharray="3 3" opacity={0.7} />
        <line x1={x(0)} x2={x(n - 1)} y1={66.5} y2={66.5} stroke="var(--line)" />
      </svg>
      <div className="strip-legend">
        <span className="strip-hover">{hover ? hover.label : `${rounds.length} 轮 · ${n} 步`}</span>
        <span className="grow" />
        <span><i className="lg acc" />LLM 预算 {usage[n - 1].llm}/{budgetL}</span>
        <span><i className="lg dash" />工具预算 {usage[n - 1].tool}/{budgetT}</span>
        <span><i className="lgd" style={{ background: "var(--fault)" }} />故障</span>
        <span><i className="lgd" style={{ background: "var(--recover)" }} />恢复</span>
      </div>
    </div>
  );
}
