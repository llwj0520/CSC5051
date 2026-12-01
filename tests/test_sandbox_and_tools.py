from tests.conftest import make_env

GOOD = dict(employee_id="EMP-1005", cost_center="CC-FIN", category="meal_client", amount=320.0,
            expense_date="2026-11-20", invoice_no="INV-2026-0312", description="client dinner")


def budget_of(sb, cc):
    return sb.query_one("SELECT available_budget FROM department_budgets WHERE cost_center=?", (cc,))["available_budget"]


def test_reimbursement_inserts_and_deducts():
    sb, acct, ex, _ = make_env()
    res = ex.execute("submit_reimbursement", GOOD)
    assert res.ok and res.data["reimbursement_id"] == "RMB-000001"
    assert budget_of(sb, "CC-FIN") == 5000 - 320
    assert acct.tool_used == 1


def test_policy_cap_is_422():
    _, _, ex, _ = make_env()
    res = ex.execute("submit_reimbursement", {**GOOD, "employee_id": "EMP-1009", "category": "travel_hotel", "amount": 680.0})
    assert not res.ok and res.error.http_status == 422 and res.error.details["cap"] == 400


def test_bad_format_is_400_with_fields():
    _, _, ex, _ = make_env()
    res = ex.execute("submit_reimbursement", {**GOOD, "employee_id": "1005", "expense_date": "2026/11/20"})
    assert not res.ok and res.error.http_status == 400
    assert set(res.error.invalid_fields) >= {"employee_id", "expense_date"}


def test_request_id_is_idempotent():
    sb, _, ex, _ = make_env()
    a = ex.execute("submit_reimbursement", {**GOOD, "request_id": "r1"})
    b = ex.execute("submit_reimbursement", {**GOOD, "request_id": "r1"})
    assert a.data["reimbursement_id"] == b.data["reimbursement_id"] and b.data["idempotent_replay"]
    assert len(sb.query("SELECT * FROM reimbursements")) == 1
    assert budget_of(sb, "CC-FIN") == 5000 - 320


def test_room_conflict_and_level_gate():
    _, _, ex, _ = make_env()
    taken = ex.execute("book_corporate_resource", dict(employee_id="EMP-1001", resource_id="ROOM-A101",
                       booking_date="2026-12-05", slot="AM", purpose="sync"))
    assert taken.error.http_status == 422
    suite = ex.execute("book_corporate_resource", dict(employee_id="EMP-1003", resource_id="HOTEL-BJ01",
                       booking_date="2026-12-05", slot="FULL_DAY", purpose="trip"))
    assert suite.error.http_status == 422


def test_snapshot_diff_roundtrip():
    sb, _, ex, _ = make_env()
    before = sb.snapshot()
    ex.execute("submit_reimbursement", GOOD)
    after = sb.snapshot()
    from src.tools.sandbox import Sandbox
    d = Sandbox.diff(before, after)
    assert len(d["reimbursements"]["added"]) == 1 and len(d["department_budgets"]["changed"]) == 1
    assert Sandbox.apply_diff(before, d) == after


def test_budget_never_exceeded():
    import pytest
    from src.core.budget import BudgetExhausted
    _, acct, ex, _ = make_env(budget=(8, 2))
    ex.execute("search_company_policy", {})
    ex.execute("search_company_policy", {})
    with pytest.raises(BudgetExhausted):
        ex.execute("search_company_policy", {})
    assert acct.tool_used == 2
