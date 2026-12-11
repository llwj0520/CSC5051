"""See TVR at work in one command: the same task, the same injected fault, two recovery policies side by side.

    python scripts/demo.py                                   # offline (scripted mock LLM), no API key, 0 cost
    python scripts/demo.py --real                            # your model from .env (LM_BASE_URL / LM_API_KEY / LM_MODEL)
    python scripts/demo.py --task T1-01 --fault RATE_LIMIT_429 --policies B2 TVR

Default: task T3-01 (submit a 320 CNY expense claim) with a POST_EXEC_TIMEOUT on the first write, i.e. the claim
is saved but the tool still answers "timeout". Simple retry (B1) submits it again; TVR checks the records first.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.llm_client import LLMSettings, OpenAICompatibleLLM, SpendLedger  # noqa: E402
from src.core.mock_llm import OracleMockLLM  # noqa: E402
from src.faults.exceptions import STATE_CHANGING_FAULTS, FaultType  # noqa: E402
from src.faults.profiles import build_profile  # noqa: E402
from src.harness.runner import run_single  # noqa: E402
from src.policies import POLICY_NAMES  # noqa: E402

BENCH = ROOT / "benchmarks" / "ent_recover_bench_60.jsonl"
HIDDEN = {"POST_EXEC_TIMEOUT": "the write DID land", "PARTIAL_EXECUTION": "the write landed half-way"}


def load_task(task_id: str) -> dict:
    if not BENCH.exists():
        from src.harness.builder import build
        build(BENCH)
    for line in BENCH.read_text(encoding="utf-8").splitlines():
        task = json.loads(line)
        if task["task_id"] == task_id:
            return task
    raise SystemExit(f"unknown task {task_id!r} (T1-01 ... T5-12, see {BENCH.name})")


def profile_for(fault: str):
    if fault.lower() == "none":
        return build_profile("none")
    ft = FaultType(fault)
    return build_profile({"name": "write_side_effects" if ft in STATE_CHANGING_FAULTS else "single", "fault": ft.value})


def describe(event: dict) -> str | None:
    t = event["type"]
    if t == "llm_call":
        return f"LLM call #{event['llm_no']}"
    if t == "tool_attempt":
        who = {"model": "model calls", "direct_retry": "retry (code)", "verify": "verify (TVR)",
               "safe_retry": "retry (TVR)"}.get(event["origin"], event["origin"])
        line = f"  {who:<14} {event['tool']}"
        if event["ok"]:
            line += "  -> ok"
        else:
            err = event["error"] or {}
            line += f"  -> ERROR {err.get('error_code', '')} {err.get('error_type', '')}"
        added = sum(len(t.get("added", [])) for name, t in (event.get("db_diff") or {}).items()
                    if name != "department_budgets")
        if added:
            line += f"  [+{added} row]"
        if event.get("injected_fault") in HIDDEN:
            line += f"   <- hidden from the agent: {HIDDEN[event['injected_fault']]}"
        return line
    if t == "policy_decision":
        act = event["action"]
        text = {
            "triage": f"triage: {event.get('error')} on this tool -> {event.get('route')}",
            "direct_retry": f"retry #{event.get('n')} in code (no LLM call)",
            "verify": "verify: query the operation records before retrying",
            "reconcile": "reconcile: the record exists, so do not submit again",
            "safe_retry": "no record found: retry the write once",
            "fail_fast": f"fail fast: {event.get('reason')}",
        }.get(act, f"{act} {event.get('reason', '')}".strip())
        return f"    [{event['policy']}] {text}"
    if t == "terminate":
        return f"stop: {event['reason']}"
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task", default="T3-01")
    ap.add_argument("--fault", default="POST_EXEC_TIMEOUT", help=f"none | {' | '.join(f.value for f in FaultType)}")
    ap.add_argument("--policies", nargs="+", default=["B1", "TVR"], choices=POLICY_NAMES)
    ap.add_argument("--real", action="store_true", help="call the model configured in .env instead of the mock")
    ap.add_argument("--budget", nargs=2, type=int, default=[8, 10], metavar=("LLM", "TOOL"))
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()

    task, profile = load_task(a.task), profile_for(a.fault)
    shared = None
    if a.real:
        settings = LLMSettings.from_env(max_retries=6)
        shared = OpenAICompatibleLLM(settings, SpendLedger(settings.spend_cap_usd))
    write_tables = set(task["expected"]["writes"])

    print(f"task {task['task_id']} (tier {task['tier']}): {task['prompt']}")
    print(f"fault: {a.fault}   budget: {a.budget[0]} LLM calls, {a.budget[1]} tool calls   "
          f"model: {'.env' if a.real else 'offline mock'}\n")
    rows = []
    for policy in a.policies:
        events: list[dict] = []
        rec = run_single(task, policy, profile, a.seed, tuple(a.budget), shared or OracleMockLLM(task),
                         "demo", trace_dir=None, on_event=events.append)
        print(f"=== {policy} " + "=" * (60 - len(policy)))
        for e in events:
            if (line := describe(e)) is not None:
                print(line)
        diff = next((e["db_diff"] for e in events if e["type"] == "run_end"), {})
        written = sum(len(diff.get(t, {}).get("added", [])) for t in write_tables)
        rows.append((policy, "PASS" if rec["success"] else "FAIL", written, rec["duplicate_count"],
                     rec["llm_calls"], rec["tool_calls"], rec["total_tokens"]))
        print()

    head = ("policy", "judge", "rows written", "duplicates", "LLM calls", "tool calls", "tokens")
    widths = [max(len(str(r[i])) for r in [head, *rows]) for i in range(len(head))]
    for r in [head, *rows]:
        print("  ".join(str(v).ljust(w) for v, w in zip(r, widths)))
    if not a.real:
        print("\n(offline mock: the LLM replays the task's reference plan, so token counts are estimates)")


if __name__ == "__main__":
    main()
