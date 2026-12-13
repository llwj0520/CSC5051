"""Regenerate every figure, table and headline number for the report and poster from results/*/runs.jsonl.

No API calls: everything is recomputed from the raw run records, so any number in the report can be traced back.

    pip install -e .[analysis]
    python scripts/generate_paper_assets.py            # -> results/paper_assets/ and results/Failure_Taxonomy.md

Outputs
    results/paper_assets/fig{1..6}_*.pdf|png   figures (vector PDF for LaTeX, 300-dpi PNG for the poster)
    results/paper_assets/tables/*.md|tex       one Markdown and one LaTeX (booktabs) file per table
    results/paper_assets/tables.md             all Markdown tables in one file
    results/paper_assets/numbers.json          headline numbers, for citing in the text
    results/Failure_Taxonomy.md                10-column failure taxonomy (PROJECT_PLAN 12.3) over all valid runs
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from scipy.stats import binomtest  # noqa: E402

from src.harness.metrics import compute_metrics, load_records, paired_bootstrap  # noqa: E402
from src.harness.taxonomy import build_taxonomy, method_outcomes, to_markdown  # noqa: E402

RESULTS = ROOT / "results"
EXPERIMENTS = ["exp1_clean", "exp2_main", "exp3_fault_matrix", "exp4_intensity", "exp5_ablation",
               "exp5b_ablation_write", "exp6_side_effects", "exp7_budget"]
POLICIES = ["B0", "B1", "B2", "B3", "TVR"]
RECOVERING = ["B1", "B2", "B3", "TVR"]

# Validated categorical order (dataviz reference palette, light mode, adjacent pairs): TVR blue, B1 orange,
# B2 aqua, B3 yellow; B0 is the no-recovery floor and stays neutral. Orange/aqua/yellow sit below 3:1 on white,
# so every chart also carries marker shapes, value labels or a legend - colour is never the only cue.
COLOR = {"TVR": "#257de0", "B1": "#f47230", "B2": "#00b894", "B3": "#f2a600", "B0": "#9c9c9c",
         "TVR-v1": "#84b9f3"}
MARKER = {"TVR": "o", "B1": "s", "B2": "^", "B3": "D", "B0": "x", "TVR-v1": "o"}
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
BLUES = LinearSegmentedColormap.from_list("blues", ["#f2f7fe", "#cce3fd", "#84b9f3", "#338ced", "#1b64be",
                                                     "#0e3d7e"])
ORANGES = LinearSegmentedColormap.from_list("oranges", ["#fff4ee", "#fcd3bd", "#f8a47a", "#f47230", "#c4561d",
                                                         "#8a3a10"])

FAULT_ORDER = ["RATE_LIMIT_429", "PRE_TIMEOUT", "MALFORMED_RESPONSE", "INVALID_ARGS_400", "POST_EXEC_TIMEOUT",
               "PERMANENT_FORBIDDEN_403"]
FAULT_LABEL = {"RATE_LIMIT_429": "429\nrate limit", "PRE_TIMEOUT": "Timeout\n(pre-exec)",
               "MALFORMED_RESPONSE": "Malformed\nresponse", "INVALID_ARGS_400": "400\ninvalid args",
               "POST_EXEC_TIMEOUT": "Timeout\n(post-write)", "PERMANENT_FORBIDDEN_403": "403\nforbidden",
               "PARTIAL_EXECUTION": "Partial\nwrite (500)"}
ABLATION = [("TVR-noTriage", "w/o Triage (M1)"), ("TVR-noVerify", "w/o Verify (M2)"),
            ("TVR-noFailFast", "w/o Fail-fast (M3)"), ("TVR+Idem", "+ Idempotency key (M4)")]
BUDGETS = [(5, 6), (8, 10), (12, 15)]


def style() -> None:
    plt.rcParams.update({
        "font.family": "sans-serif", "font.sans-serif": ["Helvetica", "Arial", "DejaVu Sans"],
        "font.size": 8, "axes.titlesize": 8.5, "axes.titlelocation": "left", "axes.titlecolor": INK,
        "axes.labelsize": 8, "axes.labelcolor": INK2, "axes.edgecolor": AXIS, "axes.linewidth": 0.6,
        "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.grid.axis": "y",
        "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.6, "xtick.color": AXIS,
        "ytick.color": AXIS, "xtick.labelcolor": INK2, "ytick.labelcolor": INK2, "xtick.major.size": 0,
        "ytick.major.size": 0, "legend.frameon": False, "legend.fontsize": 7.5, "pdf.fonttype": 42,
        "savefig.dpi": 300, "savefig.bbox": "tight", "savefig.pad_inches": 0.03,
    })


# ---------------------------------------------------------------- data helpers
def m(rows: list[dict[str, Any]], ci: bool = False) -> dict[str, Any]:
    return compute_metrics(rows, with_ci=ci) if rows else {}


def sel(rows: list[dict[str, Any]], **kw: Any) -> list[dict[str, Any]]:
    return [r for r in rows if all(r[k] == v for k, v in kw.items())]


def fired(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in rows if r["faults_injected"]]


def profile_fault(name: str) -> str:
    for f in FAULT_ORDER + ["PARTIAL_EXECUTION"]:
        if f in name:
            return f
    raise ValueError(name)


def intensity(name: str) -> tuple[float, int]:
    mt = re.match(r"mixed_p([\d.]+)_k(\d+)", name)
    return float(mt.group(1)), int(mt.group(2))


def pct(x: float, d: int = 1) -> str:
    return "-" if x != x else f"{100 * x:.{d}f}"


def ktok(x: float) -> str:
    return "-" if x in (float("inf"),) or x != x else f"{x / 1000:.1f}k"


def paired(rows: list[dict[str, Any]], a: str, b: str) -> dict[str, Any]:
    key = lambda r: (r["task_id"], r["seed"], r["fault_profile"], r["budget_llm"], r["budget_tool"])  # noqa: E731
    A = {key(r): r["success"] for r in rows if r["policy"] == a}
    B = {key(r): r["success"] for r in rows if r["policy"] == b}
    common = [k for k in A if k in B]
    a_only = sum(1 for k in common if A[k] and not B[k])
    b_only = sum(1 for k in common if B[k] and not A[k])
    boot = paired_bootstrap(rows, a, b, metric="success")
    p = binomtest(a_only, a_only + b_only, 0.5).pvalue if a_only + b_only else 1.0
    return {"pairs": len(common), "a_only": a_only, "b_only": b_only, "diff": boot["mean_diff"],
            "ci": boot["ci95"], "sign_p": p}


# ---------------------------------------------------------------- tables
class Tables:
    def __init__(self, out: Path):
        self.dir = out / "tables"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.md: list[str] = []

    def add(self, name: str, title: str, cols: list[str], rows: list[list[str]], note: str = "") -> None:
        md = [f"### {title}", "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
        md += ["| " + " | ".join(r) + " |" for r in rows]
        if note:
            md += ["", note]
        text = "\n".join(md) + "\n"
        (self.dir / f"{name}.md").write_text(text, encoding="utf-8")
        self.md.append(text)

        def esc(s: str) -> str:
            s = s.replace("\\", "\\textbackslash{}")
            for c in "%&#_$":
                s = s.replace(c, "\\" + c)
            return s.replace("^", "\\^{}").replace("¥", "CNY~").replace("±", "$\\pm$").replace("→", "$\\to$")

        tex = ["% " + title, "\\begin{tabular}{l" + "r" * (len(cols) - 1) + "}", "\\toprule",
               " & ".join(esc(c) for c in cols) + " \\\\", "\\midrule"]
        tex += [" & ".join(esc(c) for c in r) + " \\\\" for r in rows]
        tex += ["\\bottomrule", "\\end{tabular}"]
        (self.dir / f"{name}.tex").write_text("\n".join(tex) + "\n", encoding="utf-8")

    def flush(self, out: Path) -> None:
        head = "# Paper tables\n\nGenerated by `scripts/generate_paper_assets.py` from `results/*/runs.jsonl`. " \
               "Do not edit by hand.\n\n"
        (out / "tables.md").write_text(head + "\n".join(self.md), encoding="utf-8")


# ---------------------------------------------------------------- figure helpers
def bar_panel(ax, labels: list[str], values: list[float], fmt: Callable[[float], str], title: str,
              colors: list[str], err: list[tuple[float, float]] | None = None, ymax: float | None = None) -> None:
    xs = range(len(values))
    ax.bar(xs, values, width=0.62, color=colors, linewidth=0, zorder=2)
    top = max(values + ([hi for _, hi in err] if err else [])) or 1
    if err:
        lo = [v - a for v, (a, _) in zip(values, err)]
        hi = [b - v for v, (_, b) in zip(values, err)]
        ax.errorbar(xs, values, yerr=[lo, hi], fmt="none", ecolor=INK, elinewidth=0.8, capsize=2.5, zorder=3)
    for i, v in enumerate(values):
        y = (err[i][1] if err else v) + top * 0.025
        ax.text(i, y, fmt(v), ha="center", va="bottom", fontsize=7, color=INK)
    ax.set_xticks(list(xs), labels)
    ax.set_title(title)
    ax.set_ylim(0, ymax if ymax else top * 1.18)


def heat_panel(ax, grid: list[list[float]], rows: list[str], cols: list[str], cmap, vmin: float, vmax: float,
               fmt: Callable[[float], str], title: str) -> None:
    ax.imshow(grid, cmap=cmap, vmin=vmin, vmax=vmax, aspect="auto")
    for i, row in enumerate(grid):
        for j, v in enumerate(row):
            dark = (v - vmin) / (vmax - vmin or 1) > 0.55
            ax.text(j, i, fmt(v), ha="center", va="center", fontsize=7.5, color="#ffffff" if dark else INK)
    ax.set_xticks(range(len(cols)), cols, fontsize=7, rotation=30, ha="right", rotation_mode="anchor")
    ax.set_yticks(range(len(rows)), rows)
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_xticks([x - 0.5 for x in range(1, len(cols))], minor=True)
    ax.set_yticks([y - 0.5 for y in range(1, len(rows))], minor=True)
    ax.grid(which="minor", color="#ffffff", linewidth=2)
    ax.tick_params(which="minor", length=0)
    ax.set_title(title)


def save(fig, out: Path, name: str) -> None:
    fig.savefig(out / f"{name}.pdf")
    fig.savefig(out / f"{name}.png")
    plt.close(fig)


# ---------------------------------------------------------------- experiments
def exp1(data, T: Tables, N: dict) -> None:
    rows = data["exp1_clean"]
    out = []
    for p in POLICIES:
        g = m(sel(rows, policy=p))
        out.append([p, pct(g["TSR"]), f"{g['avg_llm_calls']:.2f}", f"{g['avg_tool_calls']:.2f}", ktok(g["CPS_tokens"])])
        N["exp1"][p] = {"TSR": g["TSR"], "llm": g["avg_llm_calls"], "cps_tokens": g["CPS_tokens"]}
    T.add("t0_exp1_clean", "Table 0 - exp1: fault-free baseline (60 tasks x 5 policies)",
          ["Policy", "TSR %", "LLM calls", "Tool calls", "Tokens / success"], out)


def exp2(data, T: Tables, N: dict, out: Path) -> None:
    rows = data["exp2_main"]
    G = {p: m(sel(rows, policy=p), ci=True) for p in POLICIES}
    table = []
    for p in POLICIES:
        g = G[p]
        lo, hi = g["TSR_ci95"]
        table.append([p, f"{pct(g['TSR'])} [{pct(lo)}, {pct(hi)}]", pct(g["pass^k"]), pct(g["RR"]),
                      pct(g["DAR"]), pct(g["USER"]), pct(g["BER"]), f"{g['avg_llm_calls']:.2f}",
                      f"{g['avg_tool_calls']:.2f}", ktok(g["CPS_tokens"]), f"{g['extra_charge_cny']:,.0f}"])
        N["exp2"][p] = {"TSR": g["TSR"], "ci": [lo, hi], "pass3": g["pass^k"], "RR": g["RR"], "DAR": g["DAR"],
                        "USER": g["USER"], "BER": g["BER"], "llm": g["avg_llm_calls"],
                        "cps_tokens": g["CPS_tokens"], "extra_charge_cny": g["extra_charge_cny"]}
    T.add("t1_exp2_main", "Table 1 - exp2: main comparison, mixed realistic faults (60 tasks x 3 seeds = 180 runs "
          "per policy)", ["Policy", "TSR % [95% CI]", "pass^3 %", "RR %", "DAR %", "USER %", "BER %", "LLM calls",
                          "Tool calls", "Tokens / success", "Extra charge ¥"], table,
          "TSR CI: 10,000-sample bootstrap over runs. pass^3: task solved under all three seeds. RR: success rate "
          "over runs that hit a recoverable fault. DAR: share of write tasks with a duplicated write.")

    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.25), gridspec_kw={"wspace": 0.38})
    cols = [COLOR[p] for p in POLICIES]
    bar_panel(axes[0], POLICIES, [100 * G[p]["TSR"] for p in POLICIES], lambda v: f"{v:.1f}",
              "(a) Success rate, % (95% CI)", cols,
              err=[(100 * G[p]["TSR_ci95"][0], 100 * G[p]["TSR_ci95"][1]) for p in POLICIES], ymax=112)
    bar_panel(axes[1], POLICIES, [G[p]["CPS_tokens"] / 1000 for p in POLICIES], lambda v: f"{v:.1f}k",
              "(b) Tokens per successful task", cols)
    bar_panel(axes[2], POLICIES, [100 * G[p]["DAR"] for p in POLICIES], lambda v: f"{v:.1f}",
              "(c) Duplicated writes, %", cols, ymax=max(100 * G[p]["DAR"] for p in POLICIES) * 1.3
              or 1)
    save(fig, out, "fig1_main_exp2")


def exp3(data, T: Tables, N: dict, out: Path) -> None:
    rows = fired(data["exp3_fault_matrix"])
    by = defaultdict(list)
    for r in rows:
        by[(r["policy"], profile_fault(r["fault_profile"]))].append(r)
    tsr = [[m(by[(p, f)])["TSR"] for f in FAULT_ORDER] for p in POLICIES]
    llm = [[m(by[(p, f)])["avg_llm_calls"] for f in FAULT_ORDER] for p in RECOVERING]
    table = []
    for f in FAULT_ORDER:
        n = len(by[("TVR", f)])
        cells = []
        for p in POLICIES:
            g = m(by[(p, f)])
            cells.append(f"{pct(g['TSR'], 0)} ({g['avg_llm_calls']:.2f})")
            N["exp3"].setdefault(f, {})[p] = {"TSR": g["TSR"], "llm": g["avg_llm_calls"],
                                             "cps_tokens": g["CPS_tokens"], "DAR": g["DAR"], "BER": g["BER"],
                                             "extra_charge_cny": g["extra_charge_cny"], "n": len(by[(p, f)])}
        table.append([FAULT_LABEL[f].replace("\n", " "), str(n)] + cells)
    T.add("t3_exp3_fault_matrix", "Table 3 - exp3: success rate % (LLM calls per run) by single fault type, runs "
          "where the fault fired", ["Fault", "n / policy"] + POLICIES, table,
          "Runs whose task never reached the faulted call (e.g. read-only tasks under a write fault) are excluded; "
          "every policy solved all 90 of those.")

    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.6), gridspec_kw={"width_ratios": [1, 1], "wspace": 0.16})
    cols = [FAULT_LABEL[f].replace("\n", " ") for f in FAULT_ORDER]
    heat_panel(axes[0], [[100 * v for v in r] for r in tsr], POLICIES, cols, BLUES, 0, 100, lambda v: f"{v:.0f}",
               "(a) Task success rate, %")
    heat_panel(axes[1], llm, RECOVERING, cols, ORANGES, 2, 5.5, lambda v: f"{v:.2f}", "(b) LLM calls per run")
    save(fig, out, "fig2_fault_matrix_exp3")


def exp4(data, T: Tables, N: dict, out: Path) -> None:
    rows = data["exp4_intensity"]
    v1 = load_records(RESULTS / "archive" / "tvr_v1" / "exp4_intensity" / "runs.jsonl")
    v1 = [r for r in v1 if r["policy"] == "TVR"]
    settings = [(0.15, 1), (0.3, 1), (0.5, 1), (0.3, 2), (0.3, 3)]
    get = lambda rs, p, s: m([r for r in rs if r["policy"] == p and intensity(r["fault_profile"]) == s])  # noqa
    table = []
    for s in settings:
        cells = []
        for p in RECOVERING:
            g = get(rows, p, s)
            cells.append(f"{pct(g['TSR'])} / {pct(g['BER'])}")
            N["exp4"].setdefault(f"p{s[0]}_k{s[1]}", {})[p] = {"TSR": g["TSR"], "BER": g["BER"], "DAR": g["DAR"],
                                                               "cps_tokens": g["CPS_tokens"]}
        g1 = get(v1, "TVR", s)
        N["exp4"][f"p{s[0]}_k{s[1]}"]["TVR-v1"] = {"TSR": g1["TSR"], "BER": g1["BER"]}
        table.append([f"p={s[0]:.2f}, k={s[1]}"] + cells + [pct(g1["TSR"])])
    T.add("t4_exp4_intensity", "Table 4 - exp4: fault intensity sweep, TSR % / budget-exhaustion % (60 runs per "
          "cell)", ["Setting"] + RECOVERING + ["TVR-v1 TSR"], table,
          "p = per-call fault probability; k = consecutive failures per fault (burst length). TVR-v1 stopped after "
          "its two direct retries on a transient fault; TVR (v2) hands the typed error to the model instead (D24).")

    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.45), sharey=True, gridspec_kw={"wspace": 0.08})
    panels = [(axes[0], [(0.15, 1), (0.3, 1), (0.5, 1)], [0.15, 0.30, 0.50], "Fault probability p (k = 1)",
               "(a) More frequent faults"),
              (axes[1], [(0.3, 1), (0.3, 2), (0.3, 3)], [1, 2, 3], "Burst length k (p = 0.30)",
               "(b) Longer bursts")]
    for ax, ss, xs, xlabel, title in panels:
        ys = [100 * get(v1, "TVR", s)["TSR"] for s in ss]
        ax.plot(xs, ys, color=COLOR["TVR-v1"], lw=1.2, marker="o", ms=4.5, mfc="#ffffff", mew=1.2,
                label="TVR-v1 (stops after retries)", zorder=2)
        for p in RECOVERING:
            ys = [100 * get(rows, p, s)["TSR"] for s in ss]
            ax.plot(xs, ys, color=COLOR[p], lw=1.6, marker=MARKER[p], ms=5, mec="#ffffff", mew=0.8, label=p,
                    zorder=3 if p == "TVR" else 2)
        ax.set_xticks(xs, [f"{x:.2f}" if isinstance(x, float) else str(x) for x in xs])
        ax.set_xlabel(xlabel)
        ax.set_title(title)
        ax.set_ylim(0, 100)
    axes[0].set_ylabel("Task success rate, %")
    h, lab = axes[1].get_legend_handles_labels()
    order = [lab.index(x) for x in ["TVR", "B1", "B2", "B3", "TVR-v1 (stops after retries)"]]
    axes[1].legend([h[i] for i in order], [lab[i] for i in order], loc="upper left", bbox_to_anchor=(1.01, 1.0))
    save(fig, out, "fig4_intensity_exp4")


def exp5(data, T: Tables, N: dict, out: Path) -> None:
    rows = data["exp5_ablation"]
    full = m(sel(rows, policy="TVR"))
    table = [["TVR (M1+M2+M3)", pct(full["TSR"]), "-", ktok(full["CPS_tokens"]), "-", f"{full['avg_llm_calls']:.2f}",
              pct(full["BER"]), pct(full["USER"])]]
    deltas = []
    N["exp5"]["TVR"] = {"TSR": full["TSR"], "cps_tokens": full["CPS_tokens"], "llm": full["avg_llm_calls"],
                        "BER": full["BER"], "USER": full["USER"]}
    for key, label in ABLATION:
        g = m(sel(rows, policy=key))
        pr = paired(rows, "TVR", key)
        d = (100 * (g["TSR"] - full["TSR"]), 100 * (g["CPS_tokens"] / full["CPS_tokens"] - 1),
             100 * (g["BER"] - full["BER"]))
        deltas.append(d)
        table.append([label, pct(g["TSR"]), f"{d[0]:+.1f}", ktok(g["CPS_tokens"]), f"{d[1]:+.0f}%",
                      f"{g['avg_llm_calls']:.2f}", pct(g["BER"]), pct(g["USER"])])
        N["exp5"][key] = {"TSR": g["TSR"], "cps_tokens": g["CPS_tokens"], "llm": g["avg_llm_calls"], "BER": g["BER"],
                          "USER": g["USER"], "paired_vs_TVR": pr}
    T.add("t5_exp5_ablation", "Table 5 - exp5: TVR ablation, mixed realistic faults (60 tasks x 2 seeds = 120 runs "
          "per variant)", ["Variant", "TSR %", "ΔTSR pp", "Tokens / success", "ΔTokens", "LLM calls", "BER %",
                           "USER %"], table)

    rows_b = data["exp5b_ablation_write"]
    tb = []
    for f in ["POST_EXEC_TIMEOUT", "PARTIAL_EXECUTION"]:
        for key, label in [("TVR", "TVR")] + ABLATION:
            g = m([r for r in fired(rows_b) if r["policy"] == key and profile_fault(r["fault_profile"]) == f])
            tb.append([FAULT_LABEL[f].replace("\n", " "), label, pct(g["TSR"]), pct(g["DAR"]),
                       f"{g['avg_llm_calls']:.2f}", f"{g['avg_tool_calls']:.2f}", pct(g["BER"])])
            N["exp5b"].setdefault(f, {})[key] = {"TSR": g["TSR"], "DAR": g["DAR"], "llm": g["avg_llm_calls"],
                                                 "BER": g["BER"]}
    T.add("t5b_exp5b_write_ablation", "Table 5b - exp5b: TVR ablation under write faults (tier 3-5 write tasks, "
          "fault on the first write, runs where it fired)", ["Fault", "Variant", "TSR %", "DAR %", "LLM calls",
                                                             "Tool calls", "BER %"], tb)

    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.0), sharey=True, gridspec_kw={"wspace": 0.14})
    labels = [label for _, label in ABLATION]
    titles = [f"(a) Δ success rate, pp\nfull TVR: {pct(full['TSR'])}%",
              f"(b) Δ tokens per success\nfull TVR: {ktok(full['CPS_tokens'])}",
              f"(c) Δ budget exhaustion, pp\nfull TVR: {pct(full['BER'])}%"]
    for i, ax in enumerate(axes):
        vals = [d[i] for d in deltas]
        ax.barh(range(len(vals)), vals, height=0.58, color=INK2, linewidth=0, zorder=2)
        span = max(abs(v) for v in vals) or 1
        for y, v in enumerate(vals):
            ax.text(v + (span * 0.04 if v >= 0 else -span * 0.04), y, f"{v:+.1f}" if i != 1 else f"{v:+.0f}%",
                    va="center", ha="left" if v >= 0 else "right", fontsize=7, color=INK)
        ax.axvline(0, color=AXIS, lw=0.8, zorder=1)
        ax.set_xlim(-span * 1.45, span * 1.45)
        ax.grid(axis="x", color=GRID, lw=0.6)
        ax.grid(axis="y", visible=False)
        ax.set_title(titles[i])
    axes[0].set_yticks(range(len(labels)), labels)
    axes[0].invert_yaxis()
    save(fig, out, "fig5_ablation_exp5")


def exp6(data, T: Tables, N: dict, out: Path) -> None:
    rows = fired(data["exp6_side_effects"])
    table = []
    for f in ["POST_EXEC_TIMEOUT", "PARTIAL_EXECUTION"]:
        for p in POLICIES:
            g = m([r for r in rows if r["policy"] == p and profile_fault(r["fault_profile"]) == f])
            table.append([FAULT_LABEL[f].replace("\n", " "), p, pct(g["TSR"]), pct(g["DAR"]), pct(g["USER"]),
                          f"{g['extra_charge_cny']:,.0f}", f"{g['avg_llm_calls']:.2f}", ktok(g["CPS_tokens"])])
            N["exp6"].setdefault(f, {})[p] = {"TSR": g["TSR"], "DAR": g["DAR"], "USER": g["USER"],
                                             "extra_charge_cny": g["extra_charge_cny"], "llm": g["avg_llm_calls"],
                                             "cps_tokens": g["CPS_tokens"], "n": g["n_runs"]}
    T.add("t6_exp6_side_effects", "Table 6 - exp6: write side effects (tier 3-5 write tasks, fault forced on the "
          "first write, runs where it fired)", ["Fault", "Policy", "TSR %", "DAR %", "USER %", "Extra charge ¥",
                                                "LLM calls", "Tokens / success"], table,
          "USER counts any duplicated, unintended or half-written state. A partial write leaves a main row without "
          "its ledger entry, which no policy can repair with the current tools (see Limitations).")

    post = [r for r in rows if profile_fault(r["fault_profile"]) == "POST_EXEC_TIMEOUT"]
    G = {p: m(sel(post, policy=p)) for p in POLICIES}
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.1), gridspec_kw={"wspace": 0.32})
    cols = [COLOR[p] for p in POLICIES]
    bar_panel(axes[0], POLICIES, [100 * G[p]["TSR"] for p in POLICIES], lambda v: f"{v:.0f}",
              "(a) Task success rate, %", cols, ymax=112)
    bar_panel(axes[1], POLICIES, [100 * G[p]["DAR"] for p in POLICIES], lambda v: f"{v:.0f}",
              "(b) Duplicated writes, %", cols, ymax=max(100 * G[p]["DAR"] for p in POLICIES) * 1.6 or 1)
    worst = max(POLICIES, key=lambda p: G[p]["extra_charge_cny"])
    if G[worst]["extra_charge_cny"]:
        i = POLICIES.index(worst)
        axes[1].annotate(f"¥{G[worst]['extra_charge_cny']:,.0f}\ncharged twice", (i + 0.4, 70 * G[worst]["DAR"]),
                         ha="left", va="center", fontsize=7, color=INK2)
    bar_panel(axes[2], POLICIES, [G[p]["avg_llm_calls"] for p in POLICIES], lambda v: f"{v:.2f}",
              "(c) LLM calls per run", cols)
    save(fig, out, "fig3_side_effects_exp6")


def exp7(data, T: Tables, N: dict, out: Path) -> None:
    rows = data["exp7_budget"]
    table = []
    pts: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for b in BUDGETS:
        for p in RECOVERING:
            g = m(sel(rows, policy=p, budget_llm=b[0], budget_tool=b[1]))
            table.append([f"{b[0]} / {b[1]}", p, pct(g["TSR"]), pct(g["BER"]), pct(g["DAR"]),
                          f"{g['avg_llm_calls']:.2f}", ktok(g["CPS_tokens"])])
            pts[p].append((g["CPS_tokens"] / 1000, 100 * g["TSR"]))
            N["exp7"].setdefault(f"{b[0]}_{b[1]}", {})[p] = {"TSR": g["TSR"], "BER": g["BER"], "DAR": g["DAR"],
                                                             "llm": g["avg_llm_calls"], "cps_tokens": g["CPS_tokens"]}
    T.add("t7_exp7_budget", "Table 7 - exp7: budget sensitivity, mixed realistic faults (60 runs per cell)",
          ["Budget (LLM / tool)", "Policy", "TSR %", "BER %", "DAR %", "LLM calls", "Tokens / success"], table)

    fig, ax = plt.subplots(figsize=(4.2, 2.8))
    for p in RECOVERING:
        xs, ys = zip(*pts[p])
        ax.plot(xs, ys, color=COLOR[p], lw=1.6, marker=MARKER[p], ms=5.5, mec="#ffffff", mew=0.8, label=p,
                zorder=3 if p == "TVR" else 2)
    for (x, y), b, dy in zip(pts["TVR"], BUDGETS, (0, -9, 4)):
        ax.annotate(f"{b[0]}/{b[1]}", (x, y), textcoords="offset points", xytext=(7, dy - 3), ha="left",
                    fontsize=7, color=INK2)
    ax.set_xlabel("Tokens per successful task (k) - lower is better")
    ax.set_ylabel("Task success rate, %")
    ax.set_title("Success vs cost; each line runs budget 5/6 → 8/10 → 12/15")
    ax.yaxis.set_major_locator(matplotlib.ticker.MultipleLocator(5))
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0))
    save(fig, out, "fig6_budget_pareto_exp7")


def paired_table(data, T: Tables, N: dict) -> None:
    out = []
    for exp, label in [("exp2_main", "exp2 main"), ("exp3_fault_matrix", "exp3 single faults"),
                       ("exp4_intensity", "exp4 intensity"), ("exp7_budget", "exp7 budgets")]:
        for b in ["B1", "B2", "B3"]:
            pr = paired(data[exp], "TVR", b)
            lo, hi = pr["ci"]
            out.append([label, f"TVR vs {b}", str(pr["pairs"]), str(pr["a_only"]), str(pr["b_only"]),
                        f"{100 * pr['diff']:+.1f} [{100 * lo:+.1f}, {100 * hi:+.1f}]",
                        "<0.001" if pr["sign_p"] < 0.001 else f"{pr['sign_p']:.3f}"])
            N["paired"].setdefault(exp, {})[b] = pr
    T.add("t2_paired", "Table 2 - paired comparison of TVR against each baseline (same task, seed, fault profile "
          "and budget)", ["Experiment", "Comparison", "Pairs", "Only TVR solved", "Only baseline solved",
                          "ΔTSR pp [95% CI]", "Sign test p"], out,
          "CI: 10,000-sample paired bootstrap. Sign test: exact two-sided binomial test on the discordant pairs.")


def tvr_versions(data, T: Tables, N: dict) -> None:
    out = []
    for exp in EXPERIMENTS:
        old = {r["run_id"]: r for r in load_records(RESULTS / "archive" / "tvr_v1" / exp / "runs.jsonl")}
        for p in ["TVR", "TVR-noVerify", "TVR+Idem"]:
            new = [r for r in data[exp] if r["policy"] == p]
            if not new:
                continue
            prev = [old[r["run_id"]] for r in new]
            gain = sum(1 for a, b in zip(prev, new) if b["success"] and not a["success"])
            loss = sum(1 for a, b in zip(prev, new) if a["success"] and not b["success"])
            out.append([exp, p, str(len(new)), pct(m(prev)["TSR"]), pct(m(new)["TSR"]), str(gain), str(loss)])
            N["tvr_v1_v2"].setdefault(exp, {})[p] = {"v1": m(prev)["TSR"], "v2": m(new)["TSR"], "gain": gain,
                                                     "loss": loss}
    T.add("t8_tvr_v1_v2", "Table 8 - TVR-v1 (stop after direct retries) vs TVR (hand the error to the model), "
          "same runs", ["Experiment", "Variant", "Runs", "v1 TSR %", "v2 TSR %", "Gained", "Lost"], out)


def taxonomy(data, N: dict) -> None:
    rows = [r for e in ["exp2_main", "exp3_fault_matrix", "exp4_intensity", "exp6_side_effects", "exp7_budget"]
            for r in data[e]]
    tvr = method_outcomes(rows)
    text = ["# Failure taxonomy", "",
            f"Built by `scripts/generate_paper_assets.py` from {len(rows):,} runs (exp2, exp3, exp4, exp6, exp7; "
            "DeepSeek deepseek-flash, thinking off). Columns 9-10 count only runs where that fault type was the "
            "only one injected, so a run that hit two different faults never blurs two rows. B0 is left out of "
            "column 9 because it aborts on every error.", "",
            to_markdown(build_taxonomy(rows)), "",
            "## TVR on the same runs", "",
            "| Fault | Runs | TVR solved |", "|---|---|---|"]
    for f, (ok, n) in sorted(tvr.items(), key=lambda kv: (FAULT_ORDER + ["SERVICE_UNAVAILABLE_503",
                                                                          "PARTIAL_EXECUTION"]).index(kv[0])):
        text.append(f"| {f} | {n} | {ok} ({100 * ok / n:.0f}%) |")
        N["taxonomy_tvr"][f] = [ok, n]
    (RESULTS / "Failure_Taxonomy.md").write_text("\n".join(text) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=RESULTS / "paper_assets")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    style()
    data = {e: load_records(RESULTS / e / "runs.jsonl") for e in EXPERIMENTS}
    errors = {e: sum(r["termination"] == "LLM_ERROR" for r in rs) for e, rs in data.items()}
    N: dict[str, Any] = defaultdict(dict)
    N["runs"] = {e: len(rs) for e, rs in data.items()}
    N["llm_errors"] = errors
    T = Tables(a.out)
    exp1(data, T, N)
    exp2(data, T, N, a.out)
    paired_table(data, T, N)
    exp3(data, T, N, a.out)
    exp4(data, T, N, a.out)
    exp5(data, T, N, a.out)
    exp6(data, T, N, a.out)
    exp7(data, T, N, a.out)
    tvr_versions(data, T, N)
    taxonomy(data, N)
    T.flush(a.out)
    (a.out / "numbers.json").write_text(json.dumps(N, indent=1, default=float), encoding="utf-8")
    print(f"{sum(N['runs'].values()):,} runs, LLM errors {sum(errors.values())}; assets in {a.out}")


if __name__ == "__main__":
    main()
