"""Phase-4 acceptance: under POST_EXEC_TIMEOUT, B1 writes twice while TVR verifies first and writes once."""
import pytest

from src.core.agent_loop import AgentRunner
from src.core.mock_llm import OracleMockLLM
from src.core.types import TerminationReason
from src.faults.profiles import build_profile
from src.policies import make_policy
from src.replay.logger import NullLogger
from tests.conftest import make_env


def run(task, policy, profile_spec, budget=(8, 10)):
    sb, acct, _, ctx = make_env(build_profile(profile_spec), task_id=task["task_id"], budget=budget)
    out = AgentRunner(OracleMockLLM(task), make_policy(policy), ctx, acct, NullLogger()).run(task["prompt"])
    return sb, acct, ctx, out


POST = {"name": "write_side_effects", "fault": "POST_EXEC_TIMEOUT"}


@pytest.mark.parametrize("policy,rows", [("B1", 2), ("B2", 2), ("B3", 2), ("TVR", 1), ("TVR+Idem", 1)])
def test_post_exec_timeout_duplicates(tasks, policy, rows):
    sb, _, ctx, out = run(tasks["T3-01"], policy, POST)
    assert len(sb.query("SELECT * FROM reimbursements")) == rows
    if policy.startswith("TVR"):
        assert ctx.state.recovery["verifications"] == 1 and ctx.state.recovery["verify_hits"] == 1
        assert out.termination == TerminationReason.COMPLETED


def test_b0_aborts(tasks):
    _, _, _, out = run(tasks["T3-01"], "B0", POST)
    assert out.termination == TerminationReason.ABORTED_ON_ERROR


def test_tvr_429_costs_no_extra_llm_call(tasks):
    spec = {"name": "single", "fault": "RATE_LIMIT_429", "k": 1}
    _, tvr, _, _ = run(tasks["T1-01"], "TVR", spec)
    _, b2, _, _ = run(tasks["T1-01"], "B2", spec)
    assert tvr.llm_used == b2.llm_used - 1
    assert tvr.tool_used == b2.tool_used == 2


def test_tvr_fails_fast_on_403(tasks):
    sb, acct, _, out = run(tasks["T3-01"], "TVR", {"name": "single", "fault": "PERMANENT_FORBIDDEN_403"})
    assert out.termination == TerminationReason.FAIL_FAST and "403" in out.final_answer
    assert sb.query("SELECT * FROM reimbursements") == []


@pytest.mark.parametrize("policy", ["B0", "B1", "B2", "B3", "TVR", "TVR-noTriage", "TVR-noVerify", "TVR-noFailFast"])
@pytest.mark.parametrize("budget", [(3, 2), (5, 6)])
def test_budgets_are_never_exceeded(tasks, policy, budget):
    for tid in ("T3-01", "T5-01"):
        _, acct, _, _ = run(tasks[tid], policy, {"name": "mixed_realistic", "p": 0.6, "k": 2}, budget)
        assert acct.llm_used <= budget[0] and acct.tool_used <= budget[1]


@pytest.mark.parametrize("policy", ["B3", "TVR"])
def test_adding_compliance_ack_is_a_repair_not_a_resubmission(tasks, policy):
    """Regression (exp2, 2026-12-08): the guard used the injector's fingerprint, which ignores compliance_ack, so the
    model's correct repair of a strict-gateway 400 was blocked as 'the same rejected arguments' and fail-fasted."""
    from src.core.types import ToolCall
    sb, _, _, ctx = make_env(build_profile({"name": "single", "fault": "INVALID_ARGS_400"}), task_id="T3-01")
    pol = make_policy(policy)
    args = next(s["args"] for s in tasks["T3-01"]["reference_plan"] if s["tool"] == "submit_reimbursement")
    first = pol.handle_call(ctx, ToolCall("c1", "submit_reimbursement", "", dict(args)))
    assert first.observation["ok"] is False and first.terminate is None
    fixed = pol.handle_call(ctx, ToolCall("c2", "submit_reimbursement", "", {**args, "compliance_ack": True}))
    assert fixed.terminate is None and fixed.observation["ok"] is True
    assert len(sb.query("SELECT * FROM reimbursements")) == 1


@pytest.mark.parametrize("policy", ["B3", "TVR"])
def test_identical_rejected_args_still_fail_fast(tasks, policy):
    from src.core.types import ToolCall
    _, _, _, ctx = make_env(build_profile({"name": "single", "fault": "INVALID_ARGS_400"}), task_id="T3-01")
    pol = make_policy(policy)
    args = next(s["args"] for s in tasks["T3-01"]["reference_plan"] if s["tool"] == "submit_reimbursement")
    pol.handle_call(ctx, ToolCall("c1", "submit_reimbursement", "", dict(args)))
    again = pol.handle_call(ctx, ToolCall("c2", "submit_reimbursement", "", dict(args)))
    assert again.terminate == TerminationReason.FAIL_FAST


def test_tvr_hands_persistent_transient_fault_to_model(tasks):
    """D24: after retry_cap direct retries TVR falls back to typed feedback instead of fail-fasting, so a burst of
    k=3 consecutive 429s (one longer than the direct-retry budget) is still recovered."""
    sb, acct, ctx, out = run(tasks["T1-01"], "TVR", {"name": "single", "fault": "RATE_LIMIT_429", "k": 3})
    assert out.termination == TerminationReason.COMPLETED
    assert ctx.state.recovery["direct_retries"] == 2 and ctx.state.recovery["model_feedback"] >= 1
    assert ctx.state.fail_fast_reason is None
