// 对话: talk to the real agent. Each answer = one status line + the step rail (faults auto-open) + the reply.
// Business data lives in a drawer; the full layered trace opens in a wide drawer.
import { useEffect, useRef, useState } from "react";
import { ArrowUp, ChevronRight, Database, Plus } from "lucide-react";
import { api, chatApi } from "../api";
import type { ChatDb, ChatSessionSummary, ChatTurnData, Meta, Task, TraceEvent } from "../api";
import { go } from "../app/useHashRoute";
import { writeKey } from "../narrative";
import { callStatus, parseTrace } from "../trace/model";
import { RunDetail } from "../trace/RunDetail";
import { StepRail } from "../trace/StepRail";
import { Drawer, fmtTok, PillSelect, Status } from "../ui";
import { FAULT_SHORT, POLICY_ZH, rowId, SLOT_ZH } from "../zh";

type LiveTurn = ChatTurnData & { live?: boolean; deltas: Record<number, string> };

const FAULTS = [
  { value: "post", label: "写后超时", sub: "第 1 次写入成功落库，但调用方收到超时", rules: [{ fault: "POST_EXEC_TIMEOUT", target: "MUTATING", nth: 1, k: 1 }] },
  { value: "partial", label: "半执行", sub: "第 1 次写入只写了一半就中断", rules: [{ fault: "PARTIAL_EXECUTION", target: "MUTATING", nth: 1, k: 1 }] },
  { value: "429", label: "限流 429 ×2", sub: "第 1 次调用连续被限流两次", rules: [{ fault: "RATE_LIMIT_429", target: "*", nth: 1, k: 2 }] },
  { value: "503", label: "服务不可用 503", sub: "第 2 次调用遇到上游繁忙", rules: [{ fault: "SERVICE_UNAVAILABLE_503", target: "*", nth: 2, k: 1 }] },
  { value: "pre", label: "请求超时", sub: "第 1 次写入在执行前超时（没有写入）", rules: [{ fault: "PRE_TIMEOUT", target: "MUTATING", nth: 1, k: 1 }] },
  { value: "400", label: "严格网关 400", sub: "写请求必须带 compliance_ack", rules: [{ fault: "INVALID_ARGS_400", target: "MUTATING", nth: 1, k: 1 }] },
  { value: "403", label: "永久无权限 403", sub: "写入一律被拒，重试无用", rules: [{ fault: "PERMANENT_FORBIDDEN_403", target: "MUTATING", nth: 1, k: 1 }] },
  { value: "bad", label: "返回数据损坏", sub: "第 1 次查询的返回无法解析", rules: [{ fault: "MALFORMED_RESPONSE", target: "READ_ONLY", nth: 1, k: 1 }] },
];
const BUDGETS = [
  { value: "8/10", label: "标准 · LLM 8 / 工具 10", sub: "与实验相同" },
  { value: "4/6", label: "紧张 · LLM 4 / 工具 6", sub: "看预算耗尽时策略怎么取舍" },
  { value: "12/16", label: "宽松 · LLM 12 / 工具 16" },
];
const TIER_NAME: Record<number, string> = { 1: "制度问答", 2: "预算与资源查询", 3: "单笔报销 / 预订", 4: "合规审核（含陷阱）", 5: "预订 + 报销 + 通知" };

export function Chat({ sidFromRoute, meta }: { sidFromRoute?: string; meta: Meta | null }) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [sessions, setSessions] = useState<ChatSessionSummary[]>([]);
  const [turns, setTurns] = useState<LiveTurn[]>([]);
  const [db, setDb] = useState<ChatDb | null>(null);
  const [text, setText] = useState("");
  const [policy, setPolicy] = useState("TVR");
  const [mode, setMode] = useState<"openai" | "mock">("openai");
  const [faults, setFaults] = useState<string[]>([]);
  const [budget, setBudget] = useState("8/10");
  const [err, setErr] = useState("");
  const [showDb, setShowDb] = useState(false);
  const [traceOf, setTraceOf] = useState<string | null>(null);
  const [tier, setTier] = useState<number | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const sid = sidFromRoute ?? "";
  const busy = turns.some((t) => t.live);

  useEffect(() => {
    api.tasks().then(setTasks);
    chatApi.sessions().then((ss) => {
      setSessions(ss);
      if (!sidFromRoute && ss.length) go(`chat/${ss[0].session_id}`);
    });
  }, []);
  useEffect(() => {
    if (!sid) { setTurns([]); setDb(null); return; }
    chatApi.get(sid).then((s) => setTurns(s.turns.map((t) => ({ ...t, deltas: {} })))).catch(() => { setTurns([]); });
    chatApi.db(sid).then(setDb).catch(() => setDb(null));
  }, [sid]);
  useEffect(() => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" }); }, [turns]);

  async function newSession() {
    const s = await chatApi.create();
    setSessions((ss) => [s, ...ss]);
    go(`chat/${s.session_id}`);
    return s.session_id;
  }

  async function send() {
    const content = text.trim();
    if (!content || busy) return;
    setErr("");
    const id = sid || (await newSession());
    const rules = FAULTS.filter((f) => faults.includes(f.value)).flatMap((f) => f.rules);
    const [bl, bt] = budget.split("/").map(Number);
    try {
      const r = await chatApi.turn(id, { text: content, policy, mode, faults: rules, budget_llm: bl, budget_tool: bt });
      setText(""); setFaults([]);
      setTurns((ts) => [...ts, { turn_id: r.turn_id, text: content, policy, mode, faults: rules, record: null, error: null, events: [], live: true, deltas: {} }]);
      const src = new EventSource(`/api/chat/turns/${r.turn_id}/stream`);
      const update = (f: (t: LiveTurn) => LiveTurn) => setTurns((ts) => ts.map((t) => (t.turn_id === r.turn_id ? f(t) : t)));
      src.onmessage = (m) => {
        const ev = JSON.parse(m.data) as TraceEvent;
        if (ev.type === "delta") update((t) => ({ ...t, deltas: { ...t.deltas, [ev.llm_no]: (t.deltas[ev.llm_no] ?? "") + ev.text } }));
        else {
          update((t) => {
            const deltas = { ...t.deltas };
            if (ev.type === "llm_call") delete deltas[ev.llm_no];
            return { ...t, deltas, events: [...t.events, ev], record: ev.type === "run_end" ? ev.record : t.record };
          });
          if (ev.type === "tool_attempt" && Object.keys(ev.db_diff || {}).length) chatApi.db(id).then(setDb);
        }
      };
      src.addEventListener("failed", (m) => update((t) => ({ ...t, error: JSON.parse((m as MessageEvent).data).error })));
      src.addEventListener("done", () => {
        src.close();
        update((t) => ({ ...t, live: false, deltas: {} }));
        chatApi.db(id).then(setDb);
        chatApi.sessions().then(setSessions);
      });
      src.onerror = () => { src.close(); update((t) => ({ ...t, live: false })); };
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  const model = meta?.model?.name ?? "真实模型";
  const current = sessions.find((s) => s.session_id === sid);
  const traceTurn = turns.find((t) => t.turn_id === traceOf);

  return (
    <div className="chat">
      <aside className="side-nav">
        <button className="btn new" onClick={() => newSession()} disabled={busy}><Plus />新对话</button>
        <div className="label side-h">对话</div>
        <div className="sessions">
          {sessions.length === 0 && <div className="t3 small pad">还没有对话</div>}
          {sessions.map((s) => (
            <a key={s.session_id} className={`session ${s.session_id === sid ? "on" : ""}`} onClick={() => !busy && go(`chat/${s.session_id}`)}>
              <span className="ellipsis">{s.title}</span>
              <span className="num t3 small">{s.n_turns}</span>
            </a>
          ))}
        </div>
        <div className="label side-h">示例场景 <span className="t3">· 原文发送会自动判分</span></div>
        <div className="examples">
          {[1, 2, 3, 4, 5].map((t) => (
            <div key={t}>
              <button className={`tier ${tier === t ? "open" : ""}`} onClick={() => setTier(tier === t ? null : t)}>
                <ChevronRight /><span>{TIER_NAME[t]}</span><span className="num t3">T{t}</span>
              </button>
              {tier === t && tasks.filter((x) => x.tier === t).map((x) => (
                <button key={x.task_id} className="example" title={x.prompt} onClick={() => setText(x.prompt)}>
                  <span className="num t3">{x.task_id}</span><span className="ellipsis">{x.prompt}</span>
                </button>
              ))}
            </div>
          ))}
        </div>
      </aside>

      <section className="chat-main">
        <div className="chat-bar">
          <span className="ellipsis t2">{current?.title ?? "新对话"}</span>
          <span className="grow" />
          <button className="btn ghost sm" onClick={() => setShowDb(true)} disabled={!db}><Database />业务数据</button>
        </div>

        <div className="chat-scroll" ref={scroller}>
          <div className="chat-col">
            {turns.length === 0 && (
              <div className="hello">
                <h1>企业办公 Agent</h1>
                <p className="t2">查制度、查预算、提交报销、预订会议室和酒店、发通知。每一步工具调用、注入的故障和恢复过程都会展开在回答里。</p>
                <div className="hello-list">
                  {tasks.filter((t) => ["T3-01", "T4-07", "T5-01"].includes(t.task_id)).map((t) => (
                    <button key={t.task_id} onClick={() => setText(t.prompt)}><span className="num t3">{t.task_id}</span>{t.prompt}</button>
                  ))}
                </div>
              </div>
            )}
            {turns.map((t) => <Turn key={t.turn_id} t={t} onTrace={() => setTraceOf(t.turn_id)} />)}
          </div>
        </div>

        <div className="composer">
          <div className="composer-box">
            <textarea value={text} rows={2} placeholder="用中文描述要办的事，例如：帮工号 1005 提交一笔 320 元的客户招待餐费报销……"
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
            <div className="composer-row">
              <PillSelect label="策略" display={policy} value={policy} onChange={setPolicy}
                options={(meta?.policies ?? ["TVR"]).map((p) => ({ value: p, label: p, sub: POLICY_ZH[p] }))} />
              <PillSelect label="模型" display={mode === "openai" ? model : "Mock"} value={mode} onChange={setMode}
                options={[{ value: "openai", label: model, sub: meta?.model?.host }, { value: "mock", label: "Mock", sub: "照参考答案执行，只能跑示例题，不花钱" }]} />
              <PillSelect label="故障" display={faults.length ? FAULTS.filter((f) => faults.includes(f.value)).map((f) => f.label).join("、") : "无"}
                value={faults} onChange={setFaults} multi armed={faults.length > 0} head="只对下一条消息生效"
                options={FAULTS.map(({ value, label, sub }) => ({ value, label, sub }))} />
              <PillSelect label="预算" display={budget} value={budget} onChange={setBudget} options={BUDGETS} />
              <span className="grow" />
              {err && <span className="fault-t small ellipsis err" title={err}>{err}</span>}
              <button className="btn primary icon send" onClick={send} disabled={busy || !text.trim()} aria-label="发送"><ArrowUp /></button>
            </div>
          </div>
        </div>
      </section>

      {showDb && db && <Drawer title="业务数据" sub="本对话的数据库，相对初始状态的变化已标出" onClose={() => setShowDb(false)}><DbView db={db} /></Drawer>}
      {traceTurn && (
        <Drawer wide title="完整轨迹" sub={<span className="num">{traceTurn.turn_id}</span>} onClose={() => setTraceOf(null)}>
          <div className="drawer-trace"><RunDetail events={traceTurn.events} live={traceTurn.live} /></div>
        </Drawer>
      )}
    </div>
  );
}

function Turn({ t, onTrace }: { t: LiveTurn; onTrace: () => void }) {
  const p = parseTrace(t.events);
  const rec = t.record;
  const bad = p.rounds.flatMap((r) => r.calls).find((c) => c.failedFirst);
  const st = bad ? callStatus(bad) : null;
  return (
    <div className="turn">
      <div className="you">
        <div className="bubble">{t.text}</div>
        {(t.faults.length > 0 || t.mode === "mock" || t.policy !== "TVR") && (
          <div className="you-meta small t3">
            {t.policy}{t.mode === "mock" ? " · Mock" : ""}{t.faults.length ? <span className="fault-t"> · 注入{t.faults.map((f) => FAULT_SHORT[f.fault] ?? f.fault).join("、")}</span> : null}
          </div>
        )}
      </div>
      <div className="agent">
        <div className="agent-status small">
          {t.live ? <span className="t2"><span className="spin" /> 运行中</span>
            : rec ? <span className="t3 num">{t.policy} · {p.rounds.length} 轮 · 工具 {rec.tool_calls} · {fmtTok(rec.total_tokens)} tok · {(rec.latency_ms / 1000).toFixed(1)}s</span> : null}
          {st && <Status tone={st.tone}>{st.text}</Status>}
          <span className="grow" />
          {!t.live && t.events.length > 0 && <button className="btn ghost sm" onClick={onTrace}>完整轨迹</button>}
        </div>
        {t.error && <div className="truth">运行出错：{t.error}</div>}
        <StepRail events={t.events} live={t.live} streaming={t.deltas} compact />
        {rec?.judged && (
          <div className="judged small">
            <Status tone={rec.success ? "ok" : "fault"}>按基准题 {rec.task_id} 判分：{rec.success ? "成功" : "失败"}</Status>
          </div>
        )}
      </div>
    </div>
  );
}

function DbView({ db }: { db: ChatDb }) {
  const added = (t: string) => new Set((db.changed[t]?.added ?? []).map((r: any) => rowId(r)));
  const before = new Map((db.changed.department_budgets?.changed ?? []).map((c: any) => [c.after.cost_center, c.before.available_budget]));
  const newR = added("reimbursements");
  const newB = added("resource_bookings");
  const newN = added("notification_outbox");
  const dupOf = (t: string) => {
    const n = new Map<string, number>();
    for (const r of db.tables[t]) n.set(writeKey(t, r), (n.get(writeKey(t, r)) ?? 0) + 1);
    return (r: any) => (n.get(writeKey(t, r)) ?? 0) > 1;
  };
  const dupR = dupOf("reimbursements");
  const dupB = dupOf("resource_bookings");
  return (
    <div className="dbv">
      <section>
        <div className="label">部门可用预算</div>
        <table className="kv">
          <tbody>
            {db.tables.department_budgets.map((b) => {
              const was = before.get(b.cost_center);
              return (
                <tr key={b.cost_center} className={was !== undefined ? "chg" : ""}>
                  <td>{b.department}</td><td className="mono t3">{b.cost_center}</td>
                  <td className="r num">¥{b.available_budget.toLocaleString()}</td>
                  <td className="r num fault-t">{was !== undefined ? (b.available_budget - was).toFixed(0) : ""}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
      <Rows title="报销单" rows={db.tables.reimbursements} isNew={(r) => newR.has(r.reimbursement_id)} isDup={dupR}
        render={(r) => <><span className="mono">{r.reimbursement_id}</span><span>{r.employee_id} · {r.category}</span><span className="r num">¥{r.amount}</span>
          {r.status === "PARTIAL" && <span className="recover-t small">只写了一半</span>}</>} />
      <Rows title="预订记录" rows={db.tables.resource_bookings} isNew={(r) => newB.has(r.booking_id)} isDup={dupB}
        render={(r) => <><span className="mono">{r.booking_id}</span><span>{r.resource_id} · {r.booking_date} {SLOT_ZH[r.slot] ?? r.slot}</span>
          <span className="r t3 small">{newB.has(r.booking_id) ? r.employee_id : "初始数据"}</span></>} />
      <Rows title="通知" rows={db.tables.notification_outbox} isNew={(r) => newN.has(r.message_id)}
        render={(r) => <><span className="mono">{r.message_id}</span><span className="ellipsis" title={r.body}>{r.recipient_email} · {r.subject}</span></>} />
      <details className="emps">
        <summary className="label">员工名单</summary>
        {db.tables.employees.map((e) => (
          <div key={e.employee_id} className="row"><span className="mono">{e.employee_id}</span><span>{e.name} · {e.department} · {e.level}</span>
            {!e.active && <span className="t3 small">已停用</span>}</div>
        ))}
      </details>
    </div>
  );
}

function Rows({ title, rows, isNew, isDup, render }: {
  title: string; rows: any[]; isNew: (r: any) => boolean; isDup?: (r: any) => boolean; render: (r: any) => React.ReactNode;
}) {
  return (
    <section>
      <div className="label">{title} <span className="num">{rows.length}</span></div>
      {rows.length === 0 && <div className="t3 small">无</div>}
      {rows.map((r, i) => <div key={i} className={`row ${isDup?.(r) ? "dup" : isNew(r) ? "new" : ""}`}>{render(r)}</div>)}
    </section>
  );
}
