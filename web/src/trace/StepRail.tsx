// L2 + L3: one vertical rail. Each model round is one line; rounds with a fault open by default and show the
// recovery sub-rail (fault -> triage -> verify -> conclusion -> what the model was told) and the hidden truth.
import { useEffect, useState } from "react";
import { ChevronRight, PenLine, Search } from "lucide-react";
import type { TraceEvent } from "../api";
import { faultOf } from "../narrative";
import { Markdown, Status } from "../ui";
import { ACTION_ZH, argsZh, ERROR_ZH, FAULT_SHORT, ORIGIN_ZH, ROUTE_ZH, rowId, TERMINATION_ZH, toolZh } from "../zh";
import { callStatus, isFinalRound, parseTrace, roundInfo, writtenIds } from "./model";
import type { CallEpisode } from "./model";

type Props = {
  events: TraceEvent[];
  upToSeq?: number;
  live?: boolean;
  streaming?: Record<number, string>;
  onInspect?: (seq: number) => void;
  activeSeq?: number | null;
  expandAll?: boolean;
  maxRound?: number;          // compare: reveal rounds up to this index
  divergeRound?: number | null;
  compact?: boolean;
};

export function StepRail({ events, upToSeq = Infinity, live, streaming, onInspect, activeSeq, expandAll, maxRound,
  divergeRound, compact }: Props) {
  const p = parseTrace(events, upToSeq);
  const [toggled, setToggled] = useState<Record<string, boolean>>({});
  const runId = events[0]?.run_id;
  useEffect(() => setToggled({}), [runId]);

  const rounds = p.rounds.filter((r) => !isFinalRound(r));
  const visible = maxRound === undefined ? rounds : rounds.slice(0, maxRound + 1);
  const lastIdx = rounds.length - 1;
  const showFinal = maxRound === undefined || maxRound >= rounds.length;
  const streamingText = streaming
    ? Object.entries(streaming).filter(([n, t]) => t && !p.rounds.some((r) => r.llm.type === "llm_call" && r.llm.llm_no === +n))
    : [];

  return (
    <div className={`rail ${compact ? "compact" : ""}`}>
      {visible.map((r, i) => {
        const info = roundInfo(r, i);
        const dflt = expandAll || info.hasFault || (live && i === lastIdx && !p.end);
        const open = toggled[r.key] ?? dflt;
        const thought = r.llm.type === "llm_call" ? r.llm.message?.content : "";
        return (
          <div key={r.key}>
            {divergeRound === i && <div className="diverge"><span>从这里开始不同</span></div>}
            <section id={`seq-${r.llm.seq}`} className={`rr ${open ? "open" : ""} ${info.hasFault ? "has-fault" : ""}`}>
              <button className="rr-head" onClick={() => setToggled({ ...toggled, [r.key]: !open })}>
                <span className={`node ${info.hasFault ? (info.status?.tone ?? "fault") : ""}`} />
                <span className="rr-no num">{String(info.index).padStart(2, "0")}</span>
                <span className="rr-title ellipsis">{info.title}</span>
                <span className="grow" />
                {info.status && <Status tone={info.status.tone}>{info.status.text}</Status>}
                <ChevronRight className="chev" />
              </button>
              {open && (
                <div className="rr-body">
                  {thought && <p className="thought">{thought}</p>}
                  {r.calls.map((c) => <Call key={c.key} c={c} onInspect={onInspect} activeSeq={activeSeq} />)}
                  {r.calls.length === 0 && live && <div className="t3 small pad-l"><span className="spin" /> 执行工具中</div>}
                </div>
              )}
            </section>
          </div>
        );
      })}

      {streamingText.map(([n, t]) => (
        <section key={`s${n}`} className="rr open streaming">
          <div className="rr-head static"><span className="node live" /><span className="rr-no num">··</span><span className="rr-title">模型输出中</span></div>
          <div className="rr-body"><div className="answer"><Markdown text={t} /><span className="caret" /></div></div>
        </section>
      ))}

      {live && !p.end && streamingText.length === 0 && (
        <div className="rr working"><span className="node live" /><span className="spin" /> <span className="t3">{rounds.length ? "执行中" : "模型思考中"}</span></div>
      )}

      {showFinal && p.end && <Final p={p} onInspect={onInspect} active={activeSeq === p.end.seq} compact={compact} />}
    </div>
  );
}

function Call({ c, onInspect, activeSeq }: { c: CallEpisode; onInspect?: (s: number) => void; activeSeq?: number | null }) {
  const write = c.first.kind === "MUTATING";
  const st = callStatus(c);
  const ids = writtenIds(c);
  const recovery = c.failedFirst || c.steps.length > 0;
  return (
    <div className={`call ${recovery ? "with-sub" : ""}`}>
      <div className={`call-line ${activeSeq === c.first.seq ? "active" : ""}`} onClick={() => onInspect?.(c.first.seq)}>
        <span className="kind" title={write ? "写入" : "只读"}>{write ? <PenLine /> : <Search />}</span>
        <span className="call-name">{toolZh(c.first.tool)}</span>
        <span className="call-args mono ellipsis">{argsZh(c.first.args)}</span>
        <span className="grow" />
        {ids.map((x, i) => (
          <span key={i} className={`rid mono ${c.duplicate && i > 0 ? "dup" : ""} ${x.partial ? "partial" : ""}`}>{x.id}</span>
        ))}
        {!recovery && <Status tone={st.tone}>{st.text}</Status>}
      </div>
      {recovery && (
        <div className="sub">
          {c.hiddenWrite && (
            <div className="truth">
              其实已写入 <span className="mono">{ids.filter((x) => x.viaError).map((x) => x.id).join("、")}</span>
              {c.partial ? "（只写了一半）" : ""}，调用方只看到「{c.first.error?.message}」
            </div>
          )}
          <ol className="sub-rail">
            <SubStep tone="fault" label="故障" seq={c.first.seq} active={activeSeq} onInspect={onInspect}
              text={c.first.injected_fault ? FAULT_SHORT[c.first.injected_fault] : ERROR_ZH[c.first.error?.error_type] ?? "报错"}
              note={c.first.error?.message} />
            {c.steps.map((s) => <StepItem key={s.seq} s={s} c={c} active={activeSeq} onInspect={onInspect} />)}
            {c.obs && <ObsItem c={c} active={activeSeq} onInspect={onInspect} />}
          </ol>
          <div className="sub-result"><Status tone={st.tone}>{st.text}</Status></div>
        </div>
      )}
    </div>
  );
}

function SubStep({ tone, label, text, note, seq, active, onInspect }: {
  tone: "fault" | "recover" | "muted" | "ok"; label: string; text: string; note?: string; seq: number;
  active?: number | null; onInspect?: (s: number) => void;
}) {
  return (
    <li className={`ss ${tone} ${active === seq ? "active" : ""}`} onClick={() => onInspect?.(seq)}>
      <span className="ss-label">{label}</span>
      <span className="ss-text">{text}{note && <span className="t3"> · {note}</span>}</span>
    </li>
  );
}

function StepItem({ s, c, active, onInspect }: { s: TraceEvent; c: CallEpisode; active?: number | null; onInspect?: (s: number) => void }) {
  if (s.type === "policy_decision") {
    const text = s.route ? ROUTE_ZH[s.route] ?? s.route
      : s.action === "verify" ? "调用「查已有操作记录」核对是否已写入"
      : s.action === "reconcile" ? `找到 ${rowId(s.record || {})}，不再重复提交`
      : s.action === "direct_retry" ? `第 ${s.n ?? 1} 次，参数不变`
      : s.action === "safe_retry" ? "确认没有写入，重新提交"
      : s.reason ?? "";
    const tone = s.action === "fail_fast" || s.action === "abort" ? "muted" : "recover";
    return <SubStep tone={tone} label={`${s.policy} ${ACTION_ZH[s.action] ?? s.action}`} text={text} seq={s.seq} active={active} onInspect={onInspect} />;
  }
  const added = Object.values(s.db_diff || {}).flatMap((d: any) => d.added || []);
  let text: string;
  let tone: "fault" | "recover" | "muted" = "recover";
  if (!s.ok) { text = `${toolZh(s.tool)} · 又失败：${faultOf(s)}`; tone = "fault"; }
  else if (added.length) {
    text = `${toolZh(s.tool)} · 又写入 ${added.map(rowId).join("、")}`;
    if (c.duplicate) { text += "，与前一笔重复"; tone = "fault"; }
  } else if (s.tool === "query_operation_records") text = `查到 ${s.data?.count ?? 0} 条记录`;
  else text = `${toolZh(s.tool)} · 成功`;
  return <SubStep tone={tone} label={ORIGIN_ZH[s.origin] ?? s.origin} text={text} seq={s.seq} active={active} onInspect={onInspect} />;
}

function ObsItem({ c, active, onInspect }: { c: CallEpisode; active?: number | null; onInspect?: (s: number) => void }) {
  const o = c.obs!.content || {};
  let text = "成功结果";
  if (o.terminated) text = `本轮终止：${o.reason}`;
  else if (o.recovered_via) text = `查账回执：${o.note ?? "已恢复"}`;
  else if (o.ok === false && o.error_type) text = `类型化报错（${ERROR_ZH[o.error_type] ?? o.error_type}）${o.constraint_hint ? "，附修复提示：" + o.constraint_hint : ""}`;
  else if (o.ok === false) text = `原始报错文本：${o.error}`;
  return <SubStep tone="muted" label="交回模型" text={text} seq={c.obs!.seq} active={active} onInspect={onInspect} />;
}

function Final({ p, onInspect, active, compact }: { p: ReturnType<typeof parseTrace>; onInspect?: (s: number) => void; active?: boolean; compact?: boolean }) {
  const end = p.end!;
  const lastLlm = [...p.rounds].reverse().find((r) => isFinalRound(r));
  const answer = end.final_answer || lastLlm?.llm.message?.content || "";
  const ok = end.reason === "COMPLETED";
  return (
    <section className={`rr final ${ok ? "" : "stopped"} ${active ? "active" : ""}`}>
      <div className="rr-head static" onClick={() => onInspect?.(end.seq)}>
        <span className={`node ${ok ? "ok" : "muted-end"}`} />
        <span className="rr-no num">{ok ? "回复" : "结束"}</span>
        <span className="rr-title">{ok ? "" : TERMINATION_ZH[end.reason] ?? end.reason}</span>
      </div>
      {answer && <div className={`answer ${compact ? "" : "big"}`}><Markdown text={answer} /></div>}
    </section>
  );
}
