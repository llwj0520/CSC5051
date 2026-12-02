// Aggregates for the experiments area, computed from runs.jsonl (same definitions as summarize_results.py).
import type { Experiment, RunRecord } from "../api";
import { FAULT_SHORT } from "../zh";
import { pct } from "../ui";

export const POLICY_ORDER = ["B0", "B1", "B2", "B3", "TVR", "TVR-noTriage", "TVR-noVerify", "TVR-noFailFast", "TVR+Idem"];

export type Group = "current" | "legacy" | "mock";

export function groupOf(e: Experiment): Group | null {
  if (e.name.startsWith("playground") || e.name === "chat") return null;
  if (e.name.endsWith("_mock")) return "mock";
  if (e.name.includes("__bailian_en") || e.name.includes("smoke")) return "legacy";
  return "current";
}

export const GROUP_LABEL: Record<Group, string> = {
  current: "当前 · 中文题 · DeepSeek",
  legacy: "历史 · 英文题 · 百炼",
  mock: "Mock · 只验证流程，不可用于报告",
};

export const EXP_LABEL: Record<string, string> = {
  exp1_clean: "无故障基线",
  exp2_main: "主实验 · 混合故障",
  exp3_fault_matrix: "故障类型矩阵",
  exp4_intensity: "故障强度",
  exp5_ablation: "TVR 消融",
  exp6_side_effects: "写入副作用",
  exp7_budget: "预算敏感性",
};

export function expLabel(name: string): string {
  const base = name.replace(/__bailian_en$/, "").replace(/_mock$/, "");
  return EXP_LABEL[base] ?? base;
}

export function profileLabel(p: string): string {
  if (p === "none") return "无故障";
  const key = Object.keys(FAULT_SHORT).find((k) => p.includes(k));
  if (key) return FAULT_SHORT[key];
  return p.replace(/_/g, " ");
}

export type Cell = { n: number; tsr: number; dar: number; user: number; tokPerSuccess: number; llm: number };

export function cell(rs: RunRecord[]): Cell {
  const n = rs.length;
  const ok = rs.filter((r) => r.success).length;
  const tok = rs.reduce((a, r) => a + (r.total_tokens || 0), 0);
  return {
    n,
    tsr: n ? ok / n : NaN,
    dar: n ? rs.filter((r) => r.duplicate_action).length / n : NaN,
    user: n ? rs.filter((r) => r.side_effect).length / n : NaN,
    tokPerSuccess: ok ? tok / ok : Infinity,
    llm: n ? rs.reduce((a, r) => a + r.llm_calls, 0) / n : NaN,
  };
}

export type Matrix = { policies: string[]; profiles: string[]; cells: Record<string, Record<string, Cell>>; best: Record<string, string> };

export function matrix(runs: RunRecord[]): Matrix {
  const policies = POLICY_ORDER.filter((p) => runs.some((r) => r.policy === p))
    .concat([...new Set(runs.map((r) => r.policy))].filter((p) => !POLICY_ORDER.includes(p)));
  const order = (p: string) => (p === "none" ? -1 : Object.keys(FAULT_SHORT).findIndex((k) => p.includes(k)) >>> 0);
  const profiles = [...new Set(runs.map((r) => r.fault_profile))].sort((a, b) => order(a) - order(b) || a.localeCompare(b));
  const cells: Matrix["cells"] = {};
  const best: Record<string, string> = {};
  for (const pol of policies) {
    cells[pol] = {};
    for (const pf of profiles) cells[pol][pf] = cell(runs.filter((r) => r.policy === pol && r.fault_profile === pf));
  }
  for (const pf of profiles) {
    const ranked = policies.filter((p) => cells[p][pf].n > 0 && cells[p][pf].tsr > 0)
      .sort((a, b) => cells[b][pf].tsr - cells[a][pf].tsr || cells[a][pf].tokPerSuccess - cells[b][pf].tokPerSuccess);
    const top = ranked[0];
    // only mark a winner when it actually stands out (not a tie on everything)
    if (top && ranked.some((p) => p !== top && (cells[p][pf].tsr < cells[top][pf].tsr || cells[p][pf].tokPerSuccess > cells[top][pf].tokPerSuccess * 1.02)))
      best[pf] = top;
  }
  return { policies, profiles, cells, best };
}

/** Data-driven headline: the biggest side effect, how TVR compares, and what nobody solves. */
export function headline(m: Matrix): { main: string; notes: string[] } {
  const notes: string[] = [];
  let main = "";
  const withDup = m.profiles.map((pf) => ({ pf, worst: m.policies.reduce((w, p) => (m.cells[p][pf].dar > (m.cells[w]?.[pf]?.dar ?? -1) ? p : w), m.policies[0]) }))
    .filter((x) => m.cells[x.worst][x.pf].dar > 0)
    .sort((a, b) => m.cells[b.worst][b.pf].dar - m.cells[a.worst][a.pf].dar);
  const tvr = m.policies.includes("TVR") ? "TVR" : null;
  if (withDup.length) {
    const { pf, worst } = withDup[0];
    main = `${profileLabel(pf)}下，${worst} 有 ${pct(m.cells[worst][pf].dar)} 的任务重复扣款`;
    if (tvr) {
      const t = m.cells[tvr][pf];
      main += `；TVR 为 ${pct(t.dar)}`;
      const rivals = m.policies.filter((p) => p !== tvr && m.cells[p][pf].tsr >= t.tsr - 1e-9);
      const rival = rivals.sort((a, b) => m.cells[a][pf].tokPerSuccess - m.cells[b][pf].tokPerSuccess)[0];
      if (rival && isFinite(t.tokPerSuccess) && t.tokPerSuccess < m.cells[rival][pf].tokPerSuccess) {
        const save = 1 - t.tokPerSuccess / m.cells[rival][pf].tokPerSuccess;
        main += `，且每次成功比 ${rival} 少用 ${(save * 100).toFixed(0)}% token`;
      }
    }
  } else if (m.profiles.length) {
    const pf = m.profiles[0];
    const tsrs = m.policies.map((p) => m.cells[p][pf].tsr);
    main = tsrs.every((x) => Math.abs(x - tsrs[0]) < 1e-9)
      ? `${profileLabel(pf)}下，${m.policies.length} 种策略成功率都是 ${pct(tsrs[0])}，没有任何重复或多余写入`
      : `${profileLabel(pf)}下，成功率在 ${pct(Math.min(...tsrs))} 到 ${pct(Math.max(...tsrs))} 之间`;
  }
  for (const pf of m.profiles) {
    if (m.policies.every((p) => m.cells[p][pf].tsr === 0)) notes.push(`${profileLabel(pf)}：所有策略都没能完成任务，仍是开放问题`);
  }
  return { main, notes };
}
