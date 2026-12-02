// Alternate view: the run as a three-lane structure chart (model / tool calls the model asked for / recovery).
// Monochrome nodes; only faults (red) and recovery (amber) carry colour.
import { useEffect, useMemo, useRef } from "react";
import { Controls, Handle, Position, ReactFlow, ReactFlowProvider, useReactFlow } from "@xyflow/react";
import type { NodeProps } from "@xyflow/react";
import type { TraceEvent } from "../api";
import { buildGraph, LANE_TITLES, LANE_X } from "../traceGraph";
import type { StepNode } from "../traceGraph";
import { ERROR_ZH, FAULT_SHORT, ORIGIN_ZH } from "../zh";

const KIND_LABEL: Record<string, string> = {
  start: "任务", llm: "模型", tool_read: "只读调用", tool_write: "写入调用", policy: "恢复策略", observation: "交回模型", end: "结束",
};

function StepNodeView({ data }: NodeProps<StepNode>) {
  const ev = data.event;
  const recovery = data.kind === "policy" || (ev.type === "tool_attempt" && ev.origin !== "model");
  const cls = ["sn", `k-${data.kind}`, data.failed ? "failed" : "", recovery ? "recovery" : "", data.dimmed ? "dimmed" : "",
    data.selected ? "selected" : "", data.verdict ? `v-${data.verdict}` : ""].join(" ");
  let foot: React.ReactNode = null;
  if (ev.type === "tool_attempt") {
    const ids = Object.values(ev.db_diff || {}).flatMap((d: any) => d.added || []).map((r: any) => r.reimbursement_id ?? r.booking_id ?? r.message_id);
    foot = (
      <div className="sn-foot">
        {ev.ok ? <span className="t3">成功</span> : <span className="fault-t">{ev.injected_fault ? FAULT_SHORT[ev.injected_fault] : ERROR_ZH[ev.error?.error_type] ?? "报错"}</span>}
        {ev.origin !== "model" && <span className="recover-t">{ORIGIN_ZH[ev.origin]}</span>}
        {ids.map((id: string) => <span key={id} className="mono">{id}</span>)}
      </div>
    );
  } else if (data.kind === "end" && data.record) {
    foot = <div className="sn-foot">{data.record.success ? <span className="ok-t">判定成功</span> : data.record.judged === false ? <span className="t3">不判分</span> : <span className="fault-t">判定失败</span>}</div>;
  }
  return (
    <div className={cls}>
      <Handle type="target" position={Position.Top} />
      <div className="sn-kicker"><span className="num">{String(data.step).padStart(2, "0")}</span> {KIND_LABEL[data.kind]}</div>
      <div className="sn-title">{data.title}</div>
      {data.subtitle && <div className="sn-sub">{data.subtitle}</div>}
      {foot}
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}

function LaneNode({ data }: NodeProps) {
  return <div className="lane-title">{String(data.label)}</div>;
}

const nodeTypes = { step: StepNodeView, lane: LaneNode };

function Inner({ events, upTo, activeSeq, onPick }: Props) {
  const rf = useReactFlow();
  const wrap = useRef<HTMLDivElement>(null);
  const { nodes, edges } = useMemo(() => {
    const g = buildGraph(events, { upTo, selectedSeq: activeSeq });
    const lanes = LANE_TITLES.map((label, i) => ({ id: `lane${i}`, type: "lane", position: { x: LANE_X[i], y: -64 }, data: { label }, selectable: false }));
    return { nodes: [...lanes, ...g.nodes] as any[], edges: g.edges };
  }, [events, upTo, activeSeq]);

  useEffect(() => {
    const t = setTimeout(() => {
      const w = wrap.current?.clientWidth ?? 1000; // canvas width = wrapper width
      const zoom = Math.max(0.62, Math.min(1, w / 1100));
      rf.setViewport({ x: Math.max(12, (w - 1040 * zoom) / 2), y: 84 * zoom, zoom });
    }, 30);
    return () => clearTimeout(t);
  }, [events[0]?.run_id, rf]);

  return (
    <div ref={wrap} className="structure">
      <div className="structure-key">
        <span><i className="sk line" />执行顺序</span>
        <span><i className="sk fault" />故障</span>
        <span><i className="sk rec" />恢复路径</span>
        <span className="t3">滚动查看 · 点击节点看详情</span>
      </div>
      <div className="structure-canvas">
      <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} panOnScroll nodesDraggable={false} nodesConnectable={false}
        elementsSelectable={false} minZoom={0.3} proOptions={{ hideAttribution: true }}
        onNodeClick={(_, n) => n.type === "step" && onPick?.((n as StepNode).data.event.seq)}>
        <Controls showInteractive={false} position="bottom-right" />
      </ReactFlow>
      </div>
    </div>
  );
}

type Props = { events: TraceEvent[]; upTo?: number; activeSeq?: number | null; onPick?: (seq: number) => void };

export function StructureView(props: Props) {
  return <ReactFlowProvider><Inner {...props} /></ReactFlowProvider>;
}
