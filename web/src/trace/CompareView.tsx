// Two runs of the same task under the same fault, rounds aligned; the first diverging round is marked.
import { useEffect, useMemo, useState } from "react";
import { StepForward } from "lucide-react";
import type { TraceEvent } from "../api";
import { Inspector } from "./Inspector";
import { isFinalRound, parseTrace } from "./model";
import type { Round } from "./model";
import { RunHeader } from "./RunHeader";
import { StepRail } from "./StepRail";

function signature(r: Round): string {
  return r.calls.map((c) => [c.first.tool, c.first.ok, c.steps.map((s) => s.action ?? s.origin).join("+")].join(":")).join("|");
}

export function CompareView({ a, b }: { a: TraceEvent[]; b: TraceEvent[] }) {
  const ra = useMemo(() => parseTrace(a).rounds.filter((r) => !isFinalRound(r)), [a]);
  const rb = useMemo(() => parseTrace(b).rounds.filter((r) => !isFinalRound(r)), [b]);
  const total = Math.max(ra.length, rb.length);
  const diverge = useMemo(() => {
    for (let i = 0; i < total; i++) if (!ra[i] || !rb[i] || signature(ra[i]) !== signature(rb[i])) return i;
    return null;
  }, [ra, rb]);
  const [k, setK] = useState(total);
  const [inspect, setInspect] = useState<{ side: "a" | "b"; seq: number } | null>(null);
  useEffect(() => setK(total), [a[0]?.run_id, b[0]?.run_id, total]);
  const ev = inspect ? (inspect.side === "a" ? a : b).find((e) => e.seq === inspect.seq) : undefined;

  return (
    <div className="compare">
      <div className="cmp-bar">
        <span className="t2">按推理轮次对齐{diverge !== null ? `，第 ${diverge + 1} 轮开始不同` : "，两次运行路径相同"}</span>
        <span className="grow" />
        <button className="btn ghost sm" onClick={() => setK(0)}>从头</button>
        <button className="btn sm" onClick={() => setK(Math.min(total, k + 1))} disabled={k >= total}><StepForward />同步下一步</button>
        <button className="btn ghost sm" onClick={() => setK(total)}>全部</button>
        <span className="num t3 small">{Math.min(k, total)} / {total}</span>
      </div>
      <div className="cmp-cols">
        {([["a", a], ["b", b]] as const).map(([side, evs]) => (
          <div key={side} className="cmp-col">
            <RunHeader events={evs} compact />
            <StepRail events={evs} maxRound={k >= total ? undefined : k} divergeRound={diverge} expandAll compact
              onInspect={(seq) => setInspect({ side, seq })} activeSeq={inspect?.side === side ? inspect.seq : null} />
          </div>
        ))}
      </div>
      {ev && <Inspector ev={ev} onClose={() => setInspect(null)} />}
    </div>
  );
}
