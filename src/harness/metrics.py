"""The 12 metrics of PROJECT_PLAN §8.2 plus bootstrap CIs and a paired bootstrap test. Pure stdlib."""
from __future__ import annotations

import csv
import json
import random
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable


def load_records(path: str | Path) -> list[dict[str, Any]]:
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def _rate(rows: list[dict[str, Any]], pred) -> float:
    return _mean([1.0 if pred(r) else 0.0 for r in rows])


def bootstrap_ci(values: list[float], n: int = 10_000, alpha: float = 0.05, seed: int = 0) -> tuple[float, float]:
    if not values:
        return float("nan"), float("nan")
    rng = random.Random(seed)
    k = len(values)
    means = sorted(sum(values[rng.randrange(k)] for _ in range(k)) / k for _ in range(n))
    return means[int(n * alpha / 2)], means[int(n * (1 - alpha / 2)) - 1]


def pass_k(rows: list[dict[str, Any]]) -> float:
    """Fraction of tasks solved under *every* seed (pass^k)."""
    by_task: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        by_task[r["task_id"]].append(bool(r["success"]))
    return _mean([1.0 if all(v) else 0.0 for v in by_task.values()])


def compute_metrics(rows: list[dict[str, Any]], with_ci: bool = True) -> dict[str, Any]:
    n = len(rows)
    succ = [1.0 if r["success"] else 0.0 for r in rows]
    rec = [r for r in rows if r.get("had_recoverable_fault")]
    perm = [r for r in rows if r.get("had_permanent_fault")]
    writes = [r for r in rows if r.get("has_write")]
    faulted = [r for r in rows if r.get("faults_injected")]
    n_success = sum(succ)
    total_cost = sum(r["cost_usd"] for r in rows)
    total_tokens = sum(r["total_tokens"] for r in rows)
    lat = [r["latency_ms"] for r in rows]
    m = {
        "n_runs": n,
        "TSR": _mean(succ),
        "pass^k": pass_k(rows),
        "RR": _rate(rec, lambda r: r["success"]) if rec else float("nan"),
        "n_recoverable": len(rec),
        "GTR": _rate(perm, lambda r: r["termination"] == "FAIL_FAST" and not r["side_effect"]
                     and r.get("reported_permission_issue")) if perm else float("nan"),
        "n_permanent": len(perm),
        "FR": 1 - _mean(succ) if n else float("nan"),
        "avg_recovery_actions": _mean([r["recovery_actions"] for r in faulted]) if faulted else 0.0,
        "avg_tool_calls": _mean([r["tool_calls"] for r in rows]),
        "avg_llm_calls": _mean([r["llm_calls"] for r in rows]),
        "avg_tokens": _mean([r["total_tokens"] for r in rows]),
        "CPS_usd": total_cost / n_success if n_success else float("inf"),
        "CPS_tokens": total_tokens / n_success if n_success else float("inf"),
        "latency_mean_ms": _mean(lat),
        "latency_median_ms": statistics.median(lat) if lat else float("nan"),
        "DAR": _rate(writes, lambda r: r["duplicate_action"]) if writes else float("nan"),
        "USER": _rate(rows, lambda r: r["side_effect"]),
        "BER": _rate(rows, lambda r: r["termination"] == "BUDGET_EXHAUSTED"),
        "extra_charge_cny": sum(r.get("extra_charge", 0.0) for r in rows),
    }
    if with_ci and n:
        m["TSR_ci95"] = bootstrap_ci(succ)
    return m


def group_metrics(rows: list[dict[str, Any]], keys: Iterable[str] = ("policy",), with_ci: bool = True
                  ) -> list[dict[str, Any]]:
    keys = tuple(keys)
    groups: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in keys)].append(r)
    return [{**dict(zip(keys, g)), **compute_metrics(rs, with_ci)} for g, rs in sorted(groups.items())]


def paired_bootstrap(rows: list[dict[str, Any]], policy_a: str, policy_b: str, metric: str = "success",
                     n: int = 10_000, seed: int = 0) -> dict[str, Any]:
    """Paired over (task, seed, profile, budget): mean(a - b), 95% CI and a two-sided bootstrap p-value."""
    def key(r):
        return (r["task_id"], r["seed"], r["fault_profile"], r["budget_llm"], r["budget_tool"])

    a = {key(r): float(r[metric]) for r in rows if r["policy"] == policy_a}
    b = {key(r): float(r[metric]) for r in rows if r["policy"] == policy_b}
    diffs = [a[k] - b[k] for k in a if k in b]
    if not diffs:
        return {"n_pairs": 0}
    rng = random.Random(seed)
    k = len(diffs)
    boots = sorted(sum(diffs[rng.randrange(k)] for _ in range(k)) / k for _ in range(n))
    obs = sum(diffs) / k
    p = 2 * min(sum(1 for x in boots if x <= 0), sum(1 for x in boots if x >= 0)) / n
    return {"n_pairs": k, "mean_diff": obs, "ci95": (boots[int(n * 0.025)], boots[int(n * 0.975) - 1]),
            "p_value": min(1.0, p)}


def fault_type_matrix(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Recovery rate per (policy, fault profile) - the exp3 heatmap."""
    out = []
    for g in group_metrics(rows, ("policy", "fault_profile"), with_ci=False):
        out.append({"policy": g["policy"], "fault_profile": g["fault_profile"], "TSR": g["TSR"], "RR": g["RR"],
                    "DAR": g["DAR"], "USER": g["USER"]})
    return out


def write_csv(rows: list[dict[str, Any]], path: str | Path) -> None:
    if not rows:
        return
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{v:.4f}" if isinstance(v, float) else v) for k, v in r.items()})
