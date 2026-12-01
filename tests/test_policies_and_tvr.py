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
