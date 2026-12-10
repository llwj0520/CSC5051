"""Failure taxonomy (PROJECT_PLAN §12.3): 10 columns per fault type, filled from static knowledge + real runs.

Columns: Taxonomy ID | Fault class | Error code | Trigger | Agent-visible symptom | DB state certainty |
         Recoverable? | Best recovery action | Typical baseline failure mode (observed) | Representative run_id
Observed columns count only runs where that fault type was the only one injected.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from src.faults.exceptions import FaultType

STATIC = {
    FaultType.PRE_TIMEOUT: ("F01", "I. Transient", "504 TIMEOUT", "request dropped before execution",
                            "'Request timed out (5000ms)'", "certain: unchanged", "yes", "resend in code (read) / verify then resend (write)"),
    FaultType.RATE_LIMIT_429: ("F02", "I. Transient", "429", "provider throttling",
                               "'HTTP 429: Rate limit exceeded'", "certain: unchanged", "yes", "resend in code, 0 LLM calls"),
    FaultType.SERVICE_UNAVAILABLE_503: ("F03", "I. Transient", "503", "upstream busy",
                                        "'HTTP 503: Upstream service busy'", "certain: unchanged", "yes", "resend in code, 0 LLM calls"),
    FaultType.INVALID_ARGS_400: ("F04", "II. Argument", "400", "schema/format error or strict gateway field",
                                 "typed error with invalid_fields", "certain: unchanged", "yes", "typed feedback, model repairs args (<=2)"),
    FaultType.BUSINESS_RULE_422: ("F05", "II. Argument", "422", "policy cap / budget / eligibility violation",
                                  "typed error with constraint hint", "certain: unchanged", "yes (by refusing)", "explain and refuse; never alter amount"),
    FaultType.MALFORMED_RESPONSE: ("F06", "II. Argument", "502 MALFORMED", "truncated / garbled read payload",
                                   "unparseable JSON", "certain: unchanged (read-only)", "yes", "resend read in code"),
    FaultType.PERMANENT_FORBIDDEN_403: ("F07", "III. Permanent", "403", "missing write permission",
                                        "'HTTP 403: Account lacks write permission'", "certain: unchanged", "no", "fail fast with a clear report"),
    FaultType.POST_EXEC_TIMEOUT: ("F08", "IV. State-uncertain", "504 TIMEOUT", "write committed, response lost",
                                  "identical to F01", "UNCERTAIN (actually written)", "yes", "query_operation_records, reconcile, no resend"),
    FaultType.PARTIAL_EXECUTION: ("F09", "IV. State-uncertain", "500", "main row written, ledger step skipped",
                                  "'HTTP 500: Operation interrupted'", "UNCERTAIN (half written)", "partially", "verify; escalate, never blind-resend"),
}


def failure_mode(r: dict[str, Any]) -> str | None:
    if r["success"]:
        return None
    if r.get("duplicate_action"):
        return "DUPLICATE_WRITE"
    if r.get("partial_dirty"):
        return "PARTIAL_DIRTY_STATE"
    if r.get("unintended_write"):
        return "UNINTENDED_WRITE"
    if r.get("overcharged"):
        return "OVERCHARGED_BUDGET"
    t = r["termination"]
    if t == "BUDGET_EXHAUSTED":
        return "BUDGET_EXHAUSTED"
    if t == "ABORTED_ON_ERROR":
        return "ABORTED_ON_ERROR"
    if t == "FAIL_FAST":
        return "STOPPED_UNRESOLVED"
    if t in ("LLM_ERROR", "SPEND_CAP"):
        return "INFRA_" + t
    if r.get("missing_writes"):
        return "MISSING_WRITE"
    return "WRONG_ANSWER"


def build_taxonomy(records: list[dict[str, Any]], baselines: tuple[str, ...] = ("B1", "B2", "B3"),
                   method: str = "TVR") -> list[dict[str, str]]:
    """Attribute an outcome to a fault type only when it was the sole fault type injected in that run, so a 403 run
    that also hit a 429 does not blur either row. Column 9 lists the most common baseline failure modes; the
    representative run_id is a run showing the most common one (falls back to a run of the method). B0 is left out
    by default: it aborts on every error, which says nothing about the fault."""
    modes: dict[str, Counter] = defaultdict(Counter)
    seen: set[str] = set()
    examples: dict[tuple[str, str], str] = {}
    method_run: dict[str, str] = {}
    for r in records:
        faults = set(r.get("faults_injected", []))
        if len(faults) != 1:
            continue
        (f,) = faults
        seen.add(f)
        mode = failure_mode(r)
        if r["policy"] in baselines and mode:
            key = f"{r['policy']}:{mode}"
            modes[f][key] += 1
            examples.setdefault((f, key), r["run_id"])
        elif r["policy"] == method:
            method_run.setdefault(f, r["run_id"])
    rows = []
    for ft, (tid, cls, code, trig, symptom, certainty, recov, action) in STATIC.items():
        top = modes[ft.value].most_common(3)
        observed = (", ".join(f"{k} x{v}" for k, v in top) or "(no baseline failures observed)") if ft.value in seen \
            else "(not injected; raised by the sandbox's real business rules)"
        rep = examples.get((ft.value, top[0][0])) if top else method_run.get(ft.value)
        rows.append({"Taxonomy ID": tid, "Fault class": cls, "Error code": code, "Trigger": trig,
                     "Agent-visible symptom": symptom, "DB state certainty": certainty, "Recoverable": recov,
                     "Best recovery action": action, "Baseline failure modes (observed)": observed,
                     "Representative run_id": rep or "-"})
    return rows


def method_outcomes(records: list[dict[str, Any]], method: str = "TVR") -> dict[str, tuple[int, int]]:
    """(successes, runs) of the method per fault type, over runs where that was the only fault type injected."""
    out: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in records:
        faults = set(r.get("faults_injected", []))
        if r["policy"] == method and len(faults) == 1:
            (f,) = faults
            out[f][0] += bool(r["success"])
            out[f][1] += 1
    return {k: (v[0], v[1]) for k, v in out.items()}


def to_markdown(rows: list[dict[str, str]]) -> str:
    if not rows:
        return ""
    cols = list(rows[0])
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(str(r[c]).replace("|", "/") for c in cols) + " |" for r in rows]
    return "\n".join(lines)
