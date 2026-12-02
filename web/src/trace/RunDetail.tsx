// A run, layered: L0 header -> L1 process strip -> L2/L3 step rail (or structure chart) -> L4 inspector drawer.
import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { ChevronsDownUp, ChevronsUpDown, Pause, Play, StepBack, StepForward } from "lucide-react";
import type { TraceEvent } from "../api";
import { buildSteps } from "../traceGraph";
import { Segmented } from "../ui";
import { Inspector } from "./Inspector";
import { ProcessStrip } from "./ProcessStrip";
import { RunHeader } from "./RunHeader";
import { StepRail } from "./StepRail";
import { StructureView } from "./StructureView";

type Props = { events: TraceEvent[]; live?: boolean; actions?: ReactNode };

export function RunDetail({ events, live, actions }: Props) {
  const steps = useMemo(() => buildSteps(events), [events]);
  const last = Math.max(0, steps.length - 1);
  const [view, setView] = useState<"rail" | "structure">("rail");
  const [expandAll, setExpandAll] = useState(false);
  const [inspect, setInspect] = useState<number | null>(null);
  const [step, setStep] = useState<number | null>(null); // null = show everything
  const [playing, setPlaying] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const runId = events[0]?.run_id;

  useEffect(() => { setStep(null); setPlaying(false); setInspect(null); }, [runId]);
  useEffect(() => {
    if (!playing) return;
    const t = window.setInterval(() => {
      setStep((s) => {
        const n = (s ?? -1) + 1;
        if (n >= last) { setPlaying(false); return null; }
        return n;
      });
    }, 850);
    return () => window.clearInterval(t);
  }, [playing, last]);

  const upToSeq = step === null ? Infinity : steps[step]?.seq ?? Infinity;
  const inspected = inspect !== null ? events.find((e) => e.seq === inspect) : undefined;

  const pick = (seq: number) => {
    setInspect(seq);
    const el = document.getElementById(`seq-${seq}`) ?? [...document.querySelectorAll("[id^=seq-]")]
      .map((e) => e as HTMLElement).filter((e) => +e.id.slice(4) <= seq).pop();
    el?.scrollIntoView({ behavior: "smooth", block: "center" });
  };

  return (
    <div className="run-detail">
      <div className="rd-scroll" ref={scroller}>
        <div className="rd-inner">
          <RunHeader events={events} />
          <ProcessStrip events={events} onPick={pick} activeSeq={inspect} />
          <div className="rd-toolbar">
            <Segmented value={view} onChange={setView} options={[["rail", "步骤"], ["structure", "结构图"]]} />
            {view === "rail" && (
              <button className="btn ghost sm" onClick={() => setExpandAll(!expandAll)}>
                {expandAll ? <ChevronsDownUp /> : <ChevronsUpDown />}{expandAll ? "只展开故障" : "全部展开"}
              </button>
            )}
            <span className="grow" />
            {!live && (
              <span className="player">
                <button className="btn ghost sm icon" title="上一步" onClick={() => { setPlaying(false); setStep(Math.max(0, (step ?? last) - 1)); }}><StepBack /></button>
                <button className="btn sm" onClick={() => { if (step === null) setStep(0); setPlaying(!playing); }}>
                  {playing ? <Pause /> : <Play />}{playing ? "暂停" : "逐步回放"}
                </button>
                <button className="btn ghost sm icon" title="下一步" onClick={() => { setPlaying(false); const n = (step ?? last) + 1; setStep(n >= last ? null : n); }}><StepForward /></button>
                <span className="num t3 small">{step === null ? `${last + 1} 步` : `${step + 1} / ${last + 1}`}</span>
              </span>
            )}
            {actions}
          </div>
          {view === "rail" ? (
            <StepRail events={events} upToSeq={upToSeq} live={live} onInspect={pick} activeSeq={inspect} expandAll={expandAll} />
          ) : (
            <div className="rd-structure">
              <StructureView events={events} upTo={step ?? last} activeSeq={inspect} onPick={setInspect} />
            </div>
          )}
        </div>
      </div>
      {inspected && <Inspector ev={inspected} onClose={() => setInspect(null)} />}
    </div>
  );
}
