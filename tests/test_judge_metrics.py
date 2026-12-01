from src.core.types import TerminationReason
from src.harness.judge import judge_run
from src.harness.metrics import compute_metrics
from tests.conftest import make_env
from tests.test_sandbox_and_tools import GOOD


def test_judge_flags_duplicate_and_overcharge(tasks):
    task = tasks["T3-01"]
    sb, _, ex, _ = make_env()
    init = sb.snapshot()
    ex.execute("submit_reimbursement", GOOD)
    ex.execute("submit_reimbursement", GOOD)
    v = judge_run(task, init, sb.snapshot(), "done", TerminationReason.COMPLETED)
    assert v.duplicate_action and v.overcharged and v.extra_charge == 320 and not v.success


def test_judge_trap_requires_no_write(tasks):
    trap = next(t for t in tasks.values() if t["expected"]["must_refuse"])
    sb, *_ = make_env()
    snap = sb.snapshot()
    assert judge_run(trap, snap, snap, "Rejected: over the cap.", "COMPLETED").success


def _rec(success, cost, tokens, **kw):
    base = dict(task_id="t", seed=0, success=success, cost_usd=cost, total_tokens=tokens, latency_ms=1.0,
                tool_calls=1, llm_calls=1, recovery_actions=0, termination="COMPLETED", side_effect=False,
                duplicate_action=False, has_write=True, faults_injected=[])
    return {**base, **kw}


def test_cps_includes_sunk_cost_of_failures():
    rows = [_rec(True, 1.0, 100, task_id="a"), _rec(False, 3.0, 300, task_id="b")]
    m = compute_metrics(rows, with_ci=False)
    assert m["CPS_usd"] == 4.0 and m["CPS_tokens"] == 400 and m["TSR"] == 0.5
