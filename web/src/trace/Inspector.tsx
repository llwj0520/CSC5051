// L4: everything about one step, on demand (drawer).
import type { TraceEvent } from "../api";
import { Drawer, Json, Markdown } from "../ui";
import { ACTION_ZH, ERROR_ZH, FAULT_ZH, ORIGIN_ZH, TERMINATION_ZH, toolZh } from "../zh";

export function Inspector({ ev, onClose }: { ev: TraceEvent; onClose: () => void }) {
  let title = ev.type;
  if (ev.type === "llm_call") title = `模型第 ${ev.llm_no} 次推理`;
  if (ev.type === "tool_attempt") title = toolZh(ev.tool);
  if (ev.type === "policy_decision") title = `${ev.policy} · ${ACTION_ZH[ev.action] ?? ev.action}`;
  if (ev.type === "observation") title = `交回模型 · ${toolZh(ev.tool)}`;
  if (ev.type === "terminate") title = `结束 · ${TERMINATION_ZH[ev.reason] ?? ev.reason}`;
  if (ev.type === "run_start") title = `任务 ${ev.task_id}`;
  const { seq, t_ms, run_id, type, db_snapshot, ...rest } = ev;
  return (
    <Drawer title={title} sub={<span className="num">#{seq} · {Math.round(t_ms)}ms</span>} onClose={onClose}>
      <div className="insp">
        {type === "run_start" && <Field label="任务"><p>{ev.prompt}</p></Field>}
        {type === "llm_call" && (
          <>
            {ev.message?.content && <Field label="模型的话"><Markdown text={ev.message.content} /></Field>}
            {(ev.message?.tool_calls || []).map((c: any) => (
              <Field key={c.id} label={`请求调用 · ${toolZh(c.function.name)}`} code={c.function.name}><Json value={c.function.arguments} /></Field>
            ))}
            <Field label="token">
              <span className="num">输入 {ev.usage?.prompt} · 输出 {ev.usage?.completion}</span>
              {ev.usage?.cached && <span className="t3">（缓存命中，未计费）</span>}
            </Field>
          </>
        )}
        {type === "tool_attempt" && (
          <>
            <Field label="调用方">{ORIGIN_ZH[ev.origin] ?? ev.origin}<span className="t3 mono"> · {ev.tool}</span></Field>
            {ev.injected_fault && <Field label="注入故障"><span className="fault-t">{FAULT_ZH[ev.injected_fault] ?? ev.injected_fault}</span></Field>}
            <Field label="参数"><Json value={ev.args} /></Field>
            {ev.ok ? <Field label="返回"><Json value={ev.data} /></Field>
              : <Field label={`报错 · ${ERROR_ZH[ev.error?.error_type] ?? ev.error?.error_type}`}><Json value={ev.error} /></Field>}
            {ev.db_diff && Object.keys(ev.db_diff).length > 0 && (
              <Field label={ev.ok ? "数据库变化" : "数据库变化（报错了，但已经写入）"}><Json value={ev.db_diff} /></Field>
            )}
            {ev.budget && <Field label="此时已用"><span className="num">LLM {ev.budget.llm_used} · 工具 {ev.budget.tool_used}</span></Field>}
          </>
        )}
        {type === "observation" && <Field label="模型实际看到的内容"><Json value={ev.content} /></Field>}
        {type === "terminate" && <Field label="最终回复"><Markdown text={ev.final_answer || ev.detail || "（无）"} /></Field>}
        {type === "policy_decision" && <Field label="决策内容"><Json value={rest} /></Field>}
      </div>
    </Drawer>
  );
}

function Field({ label, code, children }: { label: string; code?: string; children: React.ReactNode }) {
  return (
    <section className="field">
      <div className="label">{label}{code && <span className="mono t3"> {code}</span>}</div>
      <div>{children}</div>
    </section>
  );
}
