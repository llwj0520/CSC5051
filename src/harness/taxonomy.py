"""Failure taxonomy (PROJECT_PLAN §12.3): 10 columns per fault type, filled from static knowledge + real runs.

Columns: Taxonomy ID | Fault class | Error code | Trigger | Agent-visible symptom | DB state certainty |
         Recoverable? | Best recovery action | Typical baseline failure mode (observed) | Representative run_id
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


def build_taxonomy(records: list[dict[str, Any]], baselines: tuple[str, ...] = ("B0", "B1", "B2", "B3")
                   ) -> list[dict[str, str]]:
    modes: dict[str, Counter] = defaultdict(Counter)
    example: dict[str, str] = {}
    for r in records:
        mode = failure_mode(r)
        for f in set(r.get("faults_injected", [])):
            if r["policy"] in baselines and mode:
                modes[f][f"{r['policy']}:{mode}"] += 1
                example.setdefault(f, r["run_id"])
            elif f not in example and r["policy"] == "TVR":
                example.setdefault(f + "#tvr", r["run_id"])
    rows = []
    for ft, (tid, cls, code, trig, symptom, certainty, recov, action) in STATIC.items():
        top = ", ".join(f"{k} x{v}" for k, v in modes[ft.value].most_common(3)) or "(no failures observed)"
        rows.append({"Taxonomy ID": tid, "Fault class": cls, "Error code": code, "Trigger": trig,
                     "Agent-visible symptom": symptom, "DB state certainty": certainty, "Recoverable": recov,
                     "Best recovery action": action, "Baseline failure modes (observed)": top,
                     "Representative run_id": example.get(ft.value) or example.get(ft.value + "#tvr", "-")})
    return rows


def to_markdown(rows: list[dict[str, str]]) -> str:
    if not rows:
        return ""
    cols = list(rows[0])
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(str(r[c]).replace("|", "/") for c in cols) + " |" for r in rows]
    return "\n".join(lines)
