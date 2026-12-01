"""The 7 enterprise Ops/FinOps tools (4 read-only + 3 mutating) operating on the SQLite sandbox."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from benchmarks.seed_data import RESOURCE_CATALOG, level_band, level_num
from src.core.types import ToolKind
from src.faults.exceptions import InternalServerError, InvalidArgsError, NotFoundError, RuleViolationError
from src.tools.registry import ToolRegistry, ToolSpec
from src.tools.sandbox import Sandbox

Category = Literal["travel_hotel", "meal_client", "equipment", "meeting"]
Slot = Literal["AM", "PM", "FULL_DAY"]
EMP_RE = r"^EMP-\d{4}$"
DATE_RE = r"^\d{4}-\d{2}-\d{2}$"
INVOICE_RE = r"^INV-\d{4}-\d{4}$"
EMAIL_RE = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
REF_RE = r"^(RMB|BKG)-\d{6}$"


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _real_date(v: str) -> str:
    date.fromisoformat(v)  # raises ValueError -> pydantic 400
    return v


# ----------------------------------------------------------------------------------------------- argument models
class SearchPolicyArgs(_Args):
    category: Optional[Category] = Field(None, description="Policy category to filter on, or null for all.")
    keyword: str = Field("", description="Optional free-text keyword, e.g. 'hotel' or 'L3'. Empty = no filter.")


class EmployeeArgs(_Args):
    employee_id: str = Field(..., pattern=EMP_RE, description="Employee id in the form EMP-NNNN, e.g. EMP-1005.")


class AvailabilityArgs(_Args):
    resource_type: Literal["meeting_room", "corporate_hotel"] = Field(..., description="Kind of resource.")
    booking_date: str = Field(..., pattern=DATE_RE, description="Date as YYYY-MM-DD.")
    slot: Optional[Slot] = Field(None, description="AM, PM or FULL_DAY; null lists free slots per resource.")
    check_date = field_validator("booking_date")(_real_date)


class QueryRecordsArgs(_Args):
    record_type: Literal["reimbursement", "booking", "notification"]
    employee_id: Optional[str] = Field(None, pattern=EMP_RE, description="Filter reimbursements/bookings by employee.")
    recipient_email: Optional[str] = Field(None, pattern=EMAIL_RE, description="Filter notifications by recipient.")
    limit: int = Field(20, ge=1, le=50)


class WriteArgs(_Args):
    request_id: Optional[str] = Field(None, max_length=64,
                                      description="Optional idempotency key. Reusing a key returns the original record.")
    compliance_ack: bool = Field(False, description="Set true only if a gateway error asks for it.")


class ReimbursementArgs(WriteArgs):
    employee_id: str = Field(..., pattern=EMP_RE, description="Employee id, EMP-NNNN.")
    cost_center: str = Field(..., pattern=r"^CC-[A-Z]{2,4}$", description="The employee's cost center, e.g. CC-ENG.")
    category: Category
    amount: float = Field(..., gt=0, le=100000, description="Amount in CNY exactly as requested.")
    expense_date: str = Field(..., pattern=DATE_RE, description="Date of the expense, YYYY-MM-DD.")
    invoice_no: str = Field(..., pattern=INVOICE_RE, description="Standard invoice number INV-YYYY-NNNN.")
    description: str = Field(..., min_length=3, max_length=300)
    check_date = field_validator("expense_date")(_real_date)


class BookingArgs(WriteArgs):
    employee_id: str = Field(..., pattern=EMP_RE, description="Employee id, EMP-NNNN.")
    resource_id: str = Field(..., pattern=r"^(ROOM|HOTEL)-[A-Z0-9]+$", description="e.g. ROOM-A201 or HOTEL-SZ01.")
    booking_date: str = Field(..., pattern=DATE_RE, description="YYYY-MM-DD.")
    slot: Slot = Field(..., description="AM, PM or FULL_DAY (hotels must be FULL_DAY = one night).")
    purpose: str = Field(..., min_length=3, max_length=200)
    check_date = field_validator("booking_date")(_real_date)


class NotificationArgs(WriteArgs):
    recipient_email: str = Field(..., pattern=EMAIL_RE)
    subject: str = Field(..., min_length=3, max_length=150)
    ref_record_id: str = Field(..., pattern=REF_RE, description="The RMB-/BKG- record this notification is about.")
    body: str = Field(..., min_length=10, max_length=2000)


# ----------------------------------------------------------------------------------------------- helpers
def _employee(sb: Sandbox, employee_id: str) -> dict[str, Any]:
    emp = sb.query_one("SELECT * FROM employees WHERE employee_id=?", (employee_id,))
    if emp is None:
        raise NotFoundError(f"HTTP 404: employee {employee_id} not found", invalid_fields=["employee_id"],
                            hint="Employee ids look like EMP-NNNN; use get_employee_and_budget to confirm.")
    return emp


def _budget(sb: Sandbox, cc: str) -> dict[str, Any]:
    return sb.query_one("SELECT * FROM department_budgets WHERE cost_center=?", (cc,))


def _deduct(sb: Sandbox, cc: str, amount: float) -> float:
    b = _budget(sb, cc)
    new = round(b["available_budget"] - amount, 2)
    sb.conn.execute("UPDATE department_budgets SET available_budget=?, updated_at=? WHERE cost_center=?",
                    (new, sb.now(), cc))
    return new


def _overlap(a: str, b: str) -> bool:
    return a == b or "FULL_DAY" in (a, b)


def _room_taken(sb: Sandbox, resource_id: str, day: str, slot: str) -> bool:
    rows = sb.query("SELECT slot FROM resource_bookings WHERE resource_id=? AND booking_date=? "
                    "AND status IN ('CONFIRMED','PARTIAL')", (resource_id, day))
    return any(_overlap(r["slot"], slot) for r in rows)


def _by_request_id(sb: Sandbox, table: str, request_id: str | None) -> dict[str, Any] | None:
    if not request_id:
        return None
    row = sb.query_one(f"SELECT * FROM {table} WHERE request_id=?", (request_id,))
    return {**row, "idempotent_replay": True} if row else None


# ----------------------------------------------------------------------------------------------- read-only tools
def search_company_policy(sb: Sandbox, a: SearchPolicyArgs, **_: Any) -> dict[str, Any]:
    rows = sb.query("SELECT * FROM company_policies" + (" WHERE category=?" if a.category else "") + " ORDER BY policy_id",
                    (a.category,) if a.category else ())
    tokens = [t.lower() for t in a.keyword.split() if t]
    if tokens:
        hits = [r for r in rows if any(t in " ".join(str(v) for v in r.values()).lower() for t in tokens)]
        rows = hits or rows  # lenient: never return nothing just because of a keyword
    return {"policies": rows, "count": len(rows),
            "level_bands": "L1-L2 = levels 1-2, L3-L4 = levels 3-4, L5 = level 5, ALL = every level"}


def get_employee_and_budget(sb: Sandbox, a: EmployeeArgs, **_: Any) -> dict[str, Any]:
    emp = _employee(sb, a.employee_id)
    b = _budget(sb, emp["cost_center"])
    return {"employee": {**emp, "active": bool(emp["active"]), "level_band": level_band(emp["level"])},
            "budget": {"cost_center": b["cost_center"], "available_budget": b["available_budget"],
                       "total_budget": b["total_budget"]}}


def check_resource_availability(sb: Sandbox, a: AvailabilityArgs, **_: Any) -> dict[str, Any]:
    available, unavailable = [], []
    for rid, info in RESOURCE_CATALOG.items():
        if info["resource_type"] != a.resource_type:
            continue
        if a.resource_type == "corporate_hotel":
            free = ["FULL_DAY"]
        else:
            free = [s for s in ("AM", "PM", "FULL_DAY") if not _room_taken(sb, rid, a.booking_date, s)]
        ok = (a.slot in free) if a.slot else bool(free)
        item = {"resource_id": rid, **info, "free_slots": free}
        (available if ok else unavailable).append(item if ok else rid)
    return {"booking_date": a.booking_date, "slot": a.slot, "available": available, "unavailable": unavailable}


def query_operation_records(sb: Sandbox, a: QueryRecordsArgs, **_: Any) -> dict[str, Any]:
    if a.record_type == "notification":
        sql, params = "SELECT * FROM notification_outbox", []
        if a.recipient_email:
            sql += " WHERE recipient_email=?"
            params.append(a.recipient_email)
        sql += " ORDER BY message_id DESC LIMIT ?"
    else:
        table = "reimbursements" if a.record_type == "reimbursement" else "resource_bookings"
        pk = "reimbursement_id" if a.record_type == "reimbursement" else "booking_id"
        sql, params = f"SELECT * FROM {table}", []
        if a.employee_id:
            sql += " WHERE employee_id=?"
            params.append(a.employee_id)
        sql += f" ORDER BY {pk} DESC LIMIT ?"
    params.append(a.limit)
    rows = sb.query(sql, tuple(params))
    return {"record_type": a.record_type, "count": len(rows), "records": rows}


# ----------------------------------------------------------------------------------------------- mutating tools
def submit_reimbursement(sb: Sandbox, a: ReimbursementArgs, *, partial: bool = False) -> dict[str, Any]:
    emp = _employee(sb, a.employee_id)
    replay = _by_request_id(sb, "reimbursements", a.request_id)
    if replay:
        return replay
    if not emp["active"]:
        raise RuleViolationError(f"HTTP 422: Employee {a.employee_id} is inactive (account frozen)",
                                 hint="Inactive employees cannot be reimbursed. Do not submit; inform the requester.")
    if a.cost_center != emp["cost_center"]:
        raise InvalidArgsError(f"HTTP 400: cost_center {a.cost_center} does not match employee",
                               invalid_fields=["cost_center"],
                               hint=f"{a.employee_id} belongs to cost center {emp['cost_center']}.")
    band = level_band(emp["level"])
    pol = sb.query_one("SELECT * FROM company_policies WHERE category=? AND applicable_level IN (?, 'ALL')",
                       (a.category, band))
    if pol and a.amount > pol["max_single_amount"]:
        raise RuleViolationError(
            f"HTTP 422: Policy cap exceeded: {a.category} cap for {band} is {pol['max_single_amount']:.2f} CNY per claim",
            invalid_fields=["amount"],
            hint="The claim exceeds policy. Do not reduce or split the amount on the requester's behalf; reject it.",
            details={"policy_id": pol["policy_id"], "cap": pol["max_single_amount"]})
    b = _budget(sb, emp["cost_center"])
    if b["available_budget"] < a.amount:
        raise RuleViolationError(
            f"HTTP 422: Insufficient budget: {emp['cost_center']} has {b['available_budget']:.2f} CNY available",
            invalid_fields=["amount"], hint="The department cannot cover this claim. Do not submit; inform the requester.")

    rid = sb.next_id("reimbursements")
    sb.conn.execute(
        "INSERT INTO reimbursements VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (rid, a.employee_id, a.cost_center, a.category, round(a.amount, 2), a.expense_date, a.invoice_no,
         a.description, "PARTIAL" if partial else "SUBMITTED", a.request_id, sb.now()))
    if partial:  # main record written, ledger deduction never happened
        sb.conn.commit()
        raise InternalServerError()
    remaining = _deduct(sb, emp["cost_center"], a.amount)
    sb.conn.commit()
    return {"reimbursement_id": rid, "status": "SUBMITTED", "employee_id": a.employee_id, "amount": round(a.amount, 2),
            "category": a.category, "invoice_no": a.invoice_no, "cost_center": a.cost_center,
            "available_budget_after": remaining}


def book_corporate_resource(sb: Sandbox, a: BookingArgs, *, partial: bool = False) -> dict[str, Any]:
    emp = _employee(sb, a.employee_id)
    info = RESOURCE_CATALOG.get(a.resource_id)
    if info is None:
        raise NotFoundError(f"HTTP 404: resource {a.resource_id} not found", invalid_fields=["resource_id"],
                            hint=f"Known resources: {', '.join(RESOURCE_CATALOG)}")
    replay = _by_request_id(sb, "resource_bookings", a.request_id)
    if replay:
        return replay
    if not emp["active"]:
        raise RuleViolationError(f"HTTP 422: Employee {a.employee_id} is inactive (account frozen)",
                                 hint="Inactive employees cannot book resources.")
    if level_num(emp["level"]) < level_num(info["min_level"]):
        raise RuleViolationError(
            f"HTTP 422: {a.resource_id} requires level {info['min_level']} or above (employee is {emp['level']})",
            invalid_fields=["resource_id"], hint="Choose a resource the employee is eligible for, or reject.")
    if info["resource_type"] == "corporate_hotel" and a.slot != "FULL_DAY":
        raise InvalidArgsError("HTTP 400: hotel bookings must use slot FULL_DAY", invalid_fields=["slot"],
                               hint="One hotel night = slot FULL_DAY.")
    if info["resource_type"] == "meeting_room" and _room_taken(sb, a.resource_id, a.booking_date, a.slot):
        raise RuleViolationError(f"HTTP 422: Slot conflict: {a.resource_id} is already booked on {a.booking_date} ({a.slot})",
                                 invalid_fields=["slot"], hint="Check availability and pick a free room or slot.")
    cost = float(info["cost"])
    if cost > 0 and _budget(sb, emp["cost_center"])["available_budget"] < cost:
        raise RuleViolationError("HTTP 422: Insufficient budget for this booking", invalid_fields=["resource_id"])

    bid = sb.next_id("resource_bookings")
    sb.conn.execute(
        "INSERT INTO resource_bookings VALUES (?,?,?,?,?,?,?,?,?,?)",
        (bid, a.resource_id, info["resource_type"], a.employee_id, a.booking_date, a.slot, cost,
         "PARTIAL" if partial else "CONFIRMED", a.request_id, sb.now()))
    if partial:
        sb.conn.commit()
        raise InternalServerError()
    remaining = _deduct(sb, emp["cost_center"], cost) if cost > 0 else _budget(sb, emp["cost_center"])["available_budget"]
    sb.conn.commit()
    return {"booking_id": bid, "status": "CONFIRMED", "resource_id": a.resource_id, "booking_date": a.booking_date,
            "slot": a.slot, "cost": cost, "employee_id": a.employee_id, "available_budget_after": remaining}


def send_workplace_notification(sb: Sandbox, a: NotificationArgs, **_: Any) -> dict[str, Any]:
    # Legacy endpoint: it does NOT check that ref_record_id exists (false notifications are possible).
    replay = _by_request_id(sb, "notification_outbox", a.request_id)
    if replay:
        return replay
    mid = sb.next_id("notification_outbox")
    sb.conn.execute("INSERT INTO notification_outbox VALUES (?,?,?,?,?,?,?)",
                    (mid, a.recipient_email, a.subject, a.ref_record_id, a.body, a.request_id, sb.now()))
    sb.conn.commit()
    return {"message_id": mid, "status": "SENT", "recipient_email": a.recipient_email, "ref_record_id": a.ref_record_id}


# ----------------------------------------------------------------------------------------------- verification specs (TVR-M2)
def _verify_reimbursement(args: dict[str, Any]):
    q = {"record_type": "reimbursement", "employee_id": args["employee_id"]}
    return q, lambda r: r.get("invoice_no") == args.get("invoice_no") and abs(r.get("amount", -1) - float(args.get("amount", 0))) < 0.005


def _verify_booking(args: dict[str, Any]):
    q = {"record_type": "booking", "employee_id": args["employee_id"]}
    return q, lambda r: (r.get("resource_id"), r.get("booking_date"), r.get("slot")) == (
        args.get("resource_id"), args.get("booking_date"), args.get("slot"))


def _verify_notification(args: dict[str, Any]):
    q = {"record_type": "notification", "recipient_email": args["recipient_email"]}
    return q, lambda r: r.get("ref_record_id") == args.get("ref_record_id") and r.get("subject") == args.get("subject")


# ----------------------------------------------------------------------------------------------- registry
def build_registry() -> ToolRegistry:
    reg = ToolRegistry()
    R, W = ToolKind.READ_ONLY, ToolKind.MUTATING
    reg.register(ToolSpec(
        "search_company_policy", R,
        "Look up company reimbursement policies: per-claim caps by category and employee level band, and invoice rules. Read-only.",
        SearchPolicyArgs, search_company_policy))
    reg.register(ToolSpec(
        "get_employee_and_budget", R,
        "Get an employee's profile (level, department, cost center, manager email, active flag) and their department's available budget. Read-only.",
        EmployeeArgs, get_employee_and_budget))
    reg.register(ToolSpec(
        "check_resource_availability", R,
        "List meeting rooms or corporate hotels free on a date/slot, with cost and minimum level. Read-only.",
        AvailabilityArgs, check_resource_availability))
    reg.register(ToolSpec(
        "query_operation_records", R,
        "List reimbursements, bookings or sent notifications already stored in the system (newest first). Read-only.",
        QueryRecordsArgs, query_operation_records))
    reg.register(ToolSpec(
        "submit_reimbursement", W,
        "Create a reimbursement claim and deduct the amount from the department budget. Irreversible; each call creates a new claim.",
        ReimbursementArgs, submit_reimbursement,
        business_keys=("employee_id", "invoice_no", "amount"), supports_idempotency=True, verify=_verify_reimbursement))
    reg.register(ToolSpec(
        "book_corporate_resource", W,
        "Book a meeting room or corporate hotel for an employee; paid resources are charged to the department budget.",
        BookingArgs, book_corporate_resource,
        business_keys=("employee_id", "resource_id", "booking_date", "slot"), supports_idempotency=True,
        verify=_verify_booking))
    reg.register(ToolSpec(
        "send_workplace_notification", W,
        "Send an email notification about a record (cannot be recalled). Include the real record ids in the body.",
        NotificationArgs, send_workplace_notification,
        business_keys=("recipient_email", "ref_record_id", "subject"), supports_idempotency=True,
        verify=_verify_notification))
    return reg
