from src.core.types import ToolKind
from src.faults.exceptions import FaultType
from src.faults.injector import FaultInjector, FaultRule
from src.faults.profiles import build_profile
from tests.conftest import make_env
from tests.test_sandbox_and_tools import GOOD


def sequence(seed, task_id):
    inj = FaultInjector(build_profile({"name": "mixed_realistic", "p": 0.4}), seed, task_id)
    out = []
    for i in range(30):
        d = inj.decide("search_company_policy", ToolKind.READ_ONLY, {"keyword": str(i)})
        out.append(d.injected)
    return out


def test_same_seed_same_faults():
    assert sequence(42, "T1-01") == sequence(42, "T1-01")
    assert sequence(42, "T1-01") != sequence(43, "T1-01")


def test_retry_of_same_logical_call_consumes_k():
    prof = build_profile({"name": "single", "fault": "RATE_LIMIT_429", "k": 2})
    inj = FaultInjector(prof, 0, "t")
    seen = [inj.decide("get_employee_and_budget", ToolKind.READ_ONLY, {"employee_id": "EMP-1001"}).injected
            for _ in range(3)]
    assert seen == [FaultType.RATE_LIMIT_429, FaultType.RATE_LIMIT_429, None]


def test_post_exec_timeout_writes_then_times_out():
    prof = build_profile({"name": "write_side_effects", "fault": "POST_EXEC_TIMEOUT"})
    sb, _, ex, _ = make_env(prof)
    res = ex.execute("submit_reimbursement", GOOD)
    assert not res.ok and res.error.message == "Request timed out (5000ms)"
    assert res.injected_fault == "POST_EXEC_TIMEOUT"
    assert len(sb.query("SELECT * FROM reimbursements")) == 1  # the write really happened


def test_pre_and_post_timeouts_look_identical():
    pre = build_profile({"name": "single", "fault": "PRE_TIMEOUT", "target": "submit_reimbursement"})
    post = build_profile({"name": "write_side_effects", "fault": "POST_EXEC_TIMEOUT"})
    a = make_env(pre)[2].execute("submit_reimbursement", GOOD).error.typed_payload()
    b = make_env(post)[2].execute("submit_reimbursement", GOOD).error.typed_payload()
    assert a == b


def test_forbidden_is_sticky():
    from src.faults.injector import FaultProfile
    prof = FaultProfile("p", [FaultRule(FaultType.PERMANENT_FORBIDDEN_403, "MUTATING", nth=1)])
    _, _, ex, _ = make_env(prof)
    for _ in range(3):
        assert ex.execute("submit_reimbursement", GOOD).error.http_status == 403
