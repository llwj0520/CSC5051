// 实验: overview (headline + policy x scenario matrix) -> run list -> run detail / compare.
import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Columns2 } from "lucide-react";
import { api } from "../api";
import type { Experiment, RunRecord, TraceEvent } from "../api";
import { go, href } from "../app/useHashRoute";
import type { Route } from "../app/useHashRoute";
import { CompareView } from "../trace/CompareView";
import { RunDetail } from "../trace/RunDetail";
import { Dot, fmtTok, pct, PillSelect, Status } from "../ui";
import { POLICY_ZH } from "../zh";
import { expLabel, GROUP_LABEL, groupOf, headline, matrix, profileLabel } from "./expData";
import type { Group } from "./expData";

export function Experiments({ route }: { route: Route }) {
  const [exps, setExps] = useState<Experiment[]>([]);
  useEffect(() => { api.experiments().then(setExps).catch(console.error); }, []);
  const [, name, sub, runId] = route.parts;
  if (name && sub === "run" && runId) return <RunPage name={name} runId={runId} vs={route.query.get("vs")} />;
  if (name) return <RunList name={name} query={route.query} />;
  return <Overview exps={exps} pick={route.query.get("e")} />;
}

// ------------------------------------------------------------------------------------------- overview
function Overview({ exps, pick }: { exps: Experiment[]; pick: string | null }) {
  const groups = useMemo(() => {
    const g: Record<Group, Experiment[]> = { current: [], legacy: [], mock: [] };
    for (const e of exps) { const k = groupOf(e); if (k) g[k].push(e); }
    return g;
  }, [exps]);
  const fallback = groups.current.find((e) => e.name === "exp6_side_effects") ?? groups.current[0] ?? groups.legacy[0];
  const sel = exps.find((e) => e.name === pick) ?? fallback;
  const [runs, setRuns] = useState<RunRecord[]>([]);
  useEffect(() => { if (sel) api.runs(sel.name).then(setRuns); }, [sel?.name]);
  const m = useMemo(() => matrix(runs), [runs]);
  const h = useMemo(() => headline(m), [m]);
  const group = sel ? groupOf(sel) : null;

  return (
    <div className="page-scroll">
      <div className="exp-wrap">
        <nav className="exp-tabs">
          {(Object.keys(groups) as Group[]).filter((g) => groups[g].length).map((g) => (
            <div key={g} className={`exp-group g-${g}`}>
              <div className="label">{GROUP_LABEL[g]}</div>
              <div className="exp-list">
                {groups[g].map((e) => (
                  <a key={e.name} href={href(`exp?e=${e.name}`)} className={e.name === sel?.name ? "on" : ""}>
                    {expLabel(e.name)} <span className="num t3">{e.n_runs}</span>
                  </a>
                ))}
              </div>
            </div>
          ))}
        </nav>

        {sel && (
          <section className="exp-hero">
            <div className="rh-kicker">
              <span>{expLabel(sel.name)}</span><span className="sep" /><span className="mono">{sel.name}</span>
              <span className="sep" /><span>{runs.length} 次运行</span>
              {group === "mock" && <><span className="sep" /><span className="fault-t">Mock 结果，不可用于报告</span></>}
            </div>
            <h1 className="headline">{h.main || "加载中"}</h1>
            {h.notes.map((n) => <p key={n} className="t2 hl-note">{n}</p>)}
          </section>
        )}

        {m.policies.length > 0 && (
          <table className="matrix">
            <thead>
              <tr>
                <th className="pol-col">策略</th>
                {m.profiles.map((pf) => (
                  <th key={pf}>{profileLabel(pf)}<span className="num t3"> · {m.cells[m.policies[0]][pf].n}</span></th>
                ))}
              </tr>
            </thead>
            <tbody>
              {m.policies.map((pol) => (
                <tr key={pol}>
                  <th className="pol-col">
                    <div className="pol-name">{pol}</div>
                    <div className="pol-desc">{(POLICY_ZH[pol] ?? "").replace(/^\S+\s/, "")}</div>
                  </th>
                  {m.profiles.map((pf) => {
                    const c = m.cells[pol][pf];
                    return (
                      <td key={pf} onClick={() => go(`exp/${sel!.name}`, { policy: pol, profile: pf })}>
                        <div className="cell-top">
                          <span className="tsr num">{pct(c.tsr)}</span>
                          {m.best[pf] === pol && <Dot tone="accent" />}
                        </div>
                        <div className="tsr-bar"><span style={{ width: `${(c.tsr || 0) * 100}%` }} /></div>
                        <div className="cell-meta">
                          {c.dar > 0 ? <span className="fault-t">重复扣款 {pct(c.dar)}</span>
                            : c.user > 0 ? <span className="recover-t">副作用 {pct(c.user)}</span>
                            : <span className="t3">无副作用</span>}
                          <span className="num t3">{isFinite(c.tokPerSuccess) ? `${fmtTok(c.tokPerSuccess)}/成功` : "—"}</span>
                        </div>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {m.policies.length > 0 && (
          <p className="t3 small matrix-note">
            大数字为任务成功率；圆点标出每列最好的策略（成功率最高，同分时 token 更少）；token/成功 = 该组总 token ÷ 成功任务数。点格子查看这一组的每次运行。
          </p>
        )}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------- run list
function RunList({ name, query }: { name: string; query: URLSearchParams }) {
  const [runs, setRuns] = useState<RunRecord[]>([]);
  useEffect(() => { api.runs(name).then(setRuns); }, [name]);
  const f = { policy: query.get("policy") ?? "", profile: query.get("profile") ?? "", outcome: query.get("outcome") ?? "", task: query.get("task") ?? "" };
  const set = (k: string, v: string) => go(`exp/${name}`, { ...f, [k]: v });
  const opts = useMemo(() => ({
    policy: [...new Set(runs.map((r) => r.policy))],
    profile: [...new Set(runs.map((r) => r.fault_profile))],
    task: [...new Set(runs.map((r) => r.task_id))].sort(),
  }), [runs]);
  const shown = runs.filter((r) => (!f.policy || r.policy === f.policy) && (!f.profile || r.fault_profile === f.profile) && (!f.task || r.task_id === f.task)
    && (!f.outcome || (f.outcome === "ok" && r.success) || (f.outcome === "fail" && !r.success) || (f.outcome === "dup" && r.duplicate_action)
      || (f.outcome === "side" && r.side_effect) || (f.outcome === "fault" && r.faults_injected?.length > 0)))
    .sort((a, b) => a.task_id.localeCompare(b.task_id) || a.policy.localeCompare(b.policy));
  const outcomeOpts = [["", "全部结果"], ["ok", "成功"], ["fail", "失败"], ["dup", "重复扣款"], ["side", "有副作用"], ["fault", "触发了故障"]];

  return (
    <div className="page-scroll">
      <div className="list-wrap">
        <div className="crumb">
          <a href={href(`exp?e=${name}`)} className="btn ghost sm"><ArrowLeft />{expLabel(name)}</a>
          <span className="mono t3 small">{name}</span>
        </div>
        <div className="filters">
          <PillSelect label="策略" display={f.policy || "全部"} value={f.policy} down onChange={(v: string) => set("policy", v)}
            options={[{ value: "", label: "全部" }, ...opts.policy.map((p) => ({ value: p, label: p, sub: POLICY_ZH[p] }))]} />
          <PillSelect label="故障" display={f.profile ? profileLabel(f.profile) : "全部"} value={f.profile} down onChange={(v: string) => set("profile", v)}
            options={[{ value: "", label: "全部" }, ...opts.profile.map((p) => ({ value: p, label: profileLabel(p), sub: p }))]} />
          <PillSelect label="结果" display={outcomeOpts.find(([v]) => v === f.outcome)?.[1] ?? "全部"} value={f.outcome} down onChange={(v: string) => set("outcome", v)}
            options={outcomeOpts.map(([v, l]) => ({ value: v, label: l }))} />
          <PillSelect label="题目" display={f.task || "全部"} value={f.task} down onChange={(v: string) => set("task", v)}
            options={[{ value: "", label: "全部" }, ...opts.task.map((t) => ({ value: t, label: t }))]} />
          <span className="grow" />
          <span className="num t3 small">{shown.length} / {runs.length}</span>
        </div>
        <table className="runs">
          <thead><tr><th>题目</th><th>策略</th><th>故障</th><th>结果</th><th className="r">LLM</th><th className="r">工具</th><th className="r">token</th></tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.run_id} onClick={() => go(`exp/${name}/run/${r.run_id}`)}>
                <td className="num">{r.task_id}</td>
                <td>{r.policy}</td>
                <td className="t2">{profileLabel(r.fault_profile)}{r.faults_injected?.length ? "" : r.fault_profile !== "none" ? <span className="t3">（未触发）</span> : ""}</td>
                <td>{runOutcome(r)}</td>
                <td className="r num">{r.llm_calls}</td>
                <td className="r num">{r.tool_calls}</td>
                <td className="r num t2">{fmtTok(r.total_tokens)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function runOutcome(r: RunRecord) {
  if (r.duplicate_action) return <Status tone="fault">重复扣款</Status>;
  if (r.partial_dirty) return <Status tone="fault">半截数据</Status>;
  if (r.success) return <Status tone="ok">成功</Status>;
  if (r.unintended_write) return <Status tone="fault">多余写入</Status>;
  return <Status tone="muted">失败</Status>;
}

// ------------------------------------------------------------------------------------------- run / compare
function RunPage({ name, runId, vs }: { name: string; runId: string; vs: string | null }) {
  const [runs, setRuns] = useState<RunRecord[]>([]);
  const [ev, setEv] = useState<TraceEvent[]>([]);
  const [evB, setEvB] = useState<TraceEvent[]>([]);
  useEffect(() => { api.runs(name).then(setRuns); }, [name]);
  useEffect(() => { api.trace(name, runId).then(setEv).catch(() => setEv([])); }, [name, runId]);
  useEffect(() => { if (vs) api.trace(name, vs).then(setEvB).catch(() => setEvB([])); else setEvB([]); }, [name, vs]);
  const rec = runs.find((r) => r.run_id === runId);
  const peers = rec ? runs.filter((r) => r.task_id === rec.task_id && r.fault_profile === rec.fault_profile && r.run_id !== runId) : [];
  const vsRec = runs.find((r) => r.run_id === vs);

  const comparePill = peers.length > 0 && (
    <PillSelect label="对比" display={vsRec ? vsRec.policy : "选择策略"} value={vs ?? ""} down
      onChange={(v: string) => go(`exp/${name}/run/${runId}`, { vs: v || undefined })}
      head="同一题、同一故障下的其他策略"
      options={[...(vs ? [{ value: "", label: "取消对比" }] : []), ...peers.map((p) => ({ value: p.run_id, label: p.policy, sub: POLICY_ZH[p.policy] }))]} />
  );

  return (
    <div className="run-page">
      <div className="crumb bar">
        <a href={href(`exp/${name}` + (rec ? `?profile=${rec.fault_profile}` : ""))} className="btn ghost sm"><ArrowLeft />{expLabel(name)}</a>
        {rec && <span className="t2 small"><span className="num">{rec.task_id}</span> · {rec.policy}{vsRec ? <> <Columns2 className="ic" /> {vsRec.policy}</> : null}</span>}
        <span className="grow" />
        {vs && comparePill}
      </div>
      {vs && evB.length ? <CompareView a={ev} b={evB} />
        : ev.length ? <RunDetail events={ev} actions={comparePill} />
        : <div className="empty">加载中</div>}
    </div>
  );
}
