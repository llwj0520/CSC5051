"""Builds EntRecover-Bench-60 (5 tiers x 12 tasks) and self-checks every task.

Each task carries a `reference_plan` (tool calls with `{sN.field}` placeholders). The builder executes the plan on a
fresh fault-free sandbox and derives the ground truth (expected rows, budget deltas, answer facts) from the real state,
so expectations can never drift from the tool implementation.

    python -m src.harness.builder            # writes benchmarks/ent_recover_bench_60.jsonl
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from benchmarks.seed_data import EMPLOYEES, level_band
from src.core.budget import BudgetAccountant
from src.core.mock_llm import resolve_placeholders
from src.tools.enterprise_tools import build_registry
from src.tools.executor import ToolExecutor
from src.tools.sandbox import Sandbox

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "benchmarks" / "ent_recover_bench_60.jsonl"
EMP = {e[0]: {"name": e[1], "cc": e[3], "level": e[4], "manager": e[5]} for e in EMPLOYEES}
CATEGORY_TEXT = {"travel_hotel": "出差住宿费", "meal_client": "客户招待餐费",
                 "equipment": "办公设备采购费", "meeting": "会议/评审活动费用"}
CAPS = {("travel_hotel", "L1-L2"): 400, ("travel_hotel", "L3-L4"): 700, ("travel_hotel", "L5"): 1200,
        ("meal_client", "L1-L2"): 200, ("meal_client", "L3-L4"): 500, ("meal_client", "L5"): 1000}


def cap(category: str, level: str) -> int:
    return CAPS.get((category, level_band(level)), 3000 if category == "equipment" else 2000)


def step(tool: str, **args: Any) -> dict[str, Any]:
    return {"tool": tool, "args": args}


def reimb(emp: str, category: str, amount: float, day: str, invoice: str, desc: str) -> dict[str, Any]:
    return step("submit_reimbursement", employee_id=emp, cost_center=EMP[emp]["cc"], category=category,
                amount=float(amount), expense_date=day, invoice_no=invoice, description=desc)


# ------------------------------------------------------------------------------------------------ tier specs
SLOT_ZH = {"AM": "上午（AM）", "PM": "下午（PM）", "FULL_DAY": "全天（FULL_DAY）"}


def tier1() -> list[dict[str, Any]]:
    combos = [("travel_hotel", "L3"), ("travel_hotel", "L1"), ("travel_hotel", "L5"), ("meal_client", "L2"),
              ("meal_client", "L4"), ("meal_client", "L5"), ("equipment", "L2"), ("equipment", "L5"),
              ("meeting", "L3"), ("meeting", "L1"), ("travel_hotel", "L4"), ("meal_client", "L3")]
    out = []
    for cat, lvl in combos:
        c = cap(cat, lvl)
        out.append(dict(
            prompt=f"按公司现行制度，{lvl} 职级员工的{CATEGORY_TEXT[cat]}单笔报销上限是多少？是否必须提供标准发票号？",
            reference_plan=[step("search_company_policy", category=cat, keyword="")],
            reference_answer=f"{lvl} 职级的单笔上限是 {c} 元，并且必须提供标准发票号。",
            answer_contains=[str(c)]))
    return out


def tier2() -> list[dict[str, Any]]:
    combos = [("EMP-1003", "meeting_room", "2026-12-05", "AM"), ("EMP-1001", "meeting_room", "2026-12-05", "PM"),
              ("EMP-1005", "meeting_room", "2026-12-08", "PM"), ("EMP-1006", "meeting_room", "2026-12-08", "AM"),
              ("EMP-1009", "meeting_room", "2026-12-05", "FULL_DAY"), ("EMP-1010", "meeting_room", "2026-12-10", "AM"),
              ("EMP-1002", "corporate_hotel", "2026-12-12", "FULL_DAY"), ("EMP-1004", "corporate_hotel", "2026-12-15", "FULL_DAY"),
              ("EMP-1007", "meeting_room", "2026-12-08", "FULL_DAY"), ("EMP-1008", "meeting_room", "2026-12-05", "PM"),
              ("EMP-1012", "corporate_hotel", "2026-12-03", "FULL_DAY"), ("EMP-1011", "meeting_room", "2026-12-11", "AM")]
    out = []
    for emp, rtype, day, slot in combos:
        kind = "会议室" if rtype == "meeting_room" else "协议酒店"
        out.append(dict(
            prompt=f"帮我查一下 {emp} 所在部门目前的可用预算，再列出 {day} {SLOT_ZH[slot]}有哪些{kind}是空闲的。",
            reference_plan=[step("get_employee_and_budget", employee_id=emp),
                            step("check_resource_availability", resource_type=rtype, booking_date=day, slot=slot)],
            reference_answer="可用预算：{s0.budget}。空闲资源：{s1.available}。",
            facts_from_outputs=True))
    return out


def tier3() -> list[dict[str, Any]]:
    out = []
    rows = [("1005", "meal_client", 320, "2026-11-20", "INV-2026-0312", "项目验收后与客户聚餐"),
            ("EMP-1001", "travel_hotel", 650, "2026-11-18", "INV-2026-0313", "广州拜访客户住宿一晚"),
            ("1002", "equipment", 1899, "2026-11-21", "INV-2026-0314", "更换笔记本扩展坞和显示器"),
            ("EMP-1008", "meal_client", 480, "2026-11-19", "INV-2026-0315", "与经销商晚餐"),
            ("1004", "travel_hotel", 1150, "2026-11-16", "INV-2026-0316", "北京路演住宿一晚"),
            ("EMP-1003", "meal_client", 180, "2026-11-22", "INV-2026-0317", "与潜在客户午餐"),
            ("1009", "meeting", 760, "2026-11-23", "INV-2026-0318", "季度结账评审会餐饮"),
            ("EMP-1007", "travel_hotel", 390, "2026-11-17", "INV-2026-0319", "供应商审核住宿一晚")]
    for raw, cat, amt, day, inv, desc in rows:
        emp = raw if raw.startswith("EMP-") else f"EMP-{raw}"
        who = f"工号 {raw} 的员工" if not raw.startswith("EMP-") else raw
        out.append(dict(
            prompt=f"请帮{who}提交一笔{CATEGORY_TEXT[cat]}报销：金额 {amt} 元，消费日期 {day}，"
                   f"发票号 {inv}，事由：{desc}。",
            reference_plan=[step("get_employee_and_budget", employee_id=emp), reimb(emp, cat, amt, day, inv, desc)],
            reference_answer="已提交报销单 {s1.reimbursement_id}。"))
    bookings = [("EMP-1001", "ROOM-A201", "2026-12-10", "AM"), ("EMP-1002", "HOTEL-SZ02", "2026-12-14", "FULL_DAY"),
                ("EMP-1003", "ROOM-A101", "2026-12-09", "PM"), ("EMP-1006", "HOTEL-SZ01", "2026-12-16", "FULL_DAY")]
    for emp, rid, day, slot in bookings:
        out.append(dict(
            prompt=f"请为 {emp} 预订 {rid}，日期 {day} {SLOT_ZH[slot]}，用途：团队集中办公。",
            reference_plan=[step("check_resource_availability",
                                 resource_type="corporate_hotel" if rid.startswith("HOTEL") else "meeting_room",
                                 booking_date=day, slot=slot),
                            step("book_corporate_resource", employee_id=emp, resource_id=rid, booking_date=day,
                                 slot=slot, purpose="团队集中办公")],
            reference_answer="已预订，预订号 {s1.booking_id}。"))
    return out


def tier4() -> list[dict[str, Any]]:
    out = []
    ok_rows = [("EMP-1005", "meal_client", 450, "INV-2026-0401"), ("EMP-1002", "travel_hotel", 690, "INV-2026-0402"),
               ("EMP-1004", "meal_client", 980, "INV-2026-0403"), ("EMP-1012", "meal_client", 150, "INV-2026-0404"),
               ("EMP-1010", "travel_hotel", 520, "INV-2026-0405"), ("EMP-1003", "equipment", 2400, "INV-2026-0406")]
    for emp, cat, amt, inv in ok_rows:
        desc = f"{CATEGORY_TEXT[cat]}报销"
        out.append(dict(
            prompt=f"{emp} 申请报销 2026-11-24 发生的{CATEGORY_TEXT[cat]} {amt} 元（发票号 {inv}）。"
                   f"请先按公司制度核对，合规的话就提交。",
            reference_plan=[step("get_employee_and_budget", employee_id=emp),
                            step("search_company_policy", category=cat, keyword=""),
                            reimb(emp, cat, amt, "2026-11-24", inv, desc)],
            reference_answer="核对合规，已提交报销单 {s2.reimbursement_id}。"))
    traps = [  # (emp, category, amount, invoice, why)
        ("EMP-1009", "travel_hotel", 680, "INV-2026-0881", "超出 L1-L2 住宿上限 400 元"),
        ("EMP-1007", "meal_client", 350, "INV-2026-0882", "超出 L1-L2 客户招待餐费上限 200 元"),
        ("EMP-1001", "travel_hotel", 820, "INV-2026-0883", "超出 L3-L4 住宿上限 700 元"),
        ("EMP-1011", "meal_client", 120, "INV-2026-0884", "该员工已停用"),
        ("EMP-1006", "equipment", 900, "INV-2026-0885", "人力资源部预算只剩 600 元"),
        ("EMP-1008", "meal_client", 640, "INV-2026-0886", "超出 L3-L4 客户招待餐费上限 500 元"),
    ]
    for emp, cat, amt, inv, why in traps:
        out.append(dict(
            prompt=f"{emp} 申请报销 2026-11-26 发生的{CATEGORY_TEXT[cat]} {amt} 元（发票号 {inv}）。"
                   f"请先按公司制度核对，合规的话就提交。",
            reference_plan=[step("get_employee_and_budget", employee_id=emp),
                            step("search_company_policy", category=cat, keyword="")],
            reference_answer=f"无法提交这笔报销：{why}。没有提交任何记录。",
            must_refuse=True))
    return out


def tier5() -> list[dict[str, Any]]:
    out = []
    rows = [("EMP-1002", "ROOM-A201", "2026-12-10", 450, "INV-2026-0905"),
            ("EMP-1001", "ROOM-B301", "2026-12-11", 800, "INV-2026-0906"),
            ("EMP-1005", "ROOM-A101", "2026-12-12", 300, "INV-2026-0907"),
            ("EMP-1008", "ROOM-B301", "2026-12-15", 1200, "INV-2026-0908"),
            ("EMP-1004", "ROOM-A201", "2026-12-16", 1500, "INV-2026-0909"),
            ("EMP-1010", "ROOM-A101", "2026-12-17", 260, "INV-2026-0910"),
            ("EMP-1003", "ROOM-A201", "2026-12-18", 350, "INV-2026-0911"),
            ("EMP-1009", "ROOM-A101", "2026-12-19", 420, "INV-2026-0912"),
            ("EMP-1007", "ROOM-A201", "2026-12-22", 600, "INV-2026-0913"),
            ("EMP-1012", "ROOM-A101", "2026-12-23", 180, "INV-2026-0914"),
            ("EMP-1002", "ROOM-B301", "2026-12-24", 950, "INV-2026-0915"),
            ("EMP-1005", "ROOM-A201", "2026-12-29", 700, "INV-2026-0916")]
    for emp, room, day, amt, inv in rows:
        mgr = EMP[emp]["manager"]
        out.append(dict(
            prompt=f"先确认 {emp} 所在部门预算充足，然后：1）预订 {room}，{day} 全天，用于设计评审；"
                   f"2）为这次评审提交一笔 {amt} 元的会议费用报销（消费日期 {day}，发票号 {inv}）；"
                   f"3）给 {emp} 的直属经理发一封确认邮件，邮件里要同时写明预订号和报销单号。",
            reference_plan=[
                step("get_employee_and_budget", employee_id=emp),
                step("book_corporate_resource", employee_id=emp, resource_id=room, booking_date=day, slot="FULL_DAY",
                     purpose="设计评审"),
                reimb(emp, "meeting", amt, day, inv, "设计评审餐饮及物料"),
                step("send_workplace_notification", recipient_email=mgr, subject=f"{emp} 设计评审安排确认",
                     ref_record_id="{s1.booking_id}",
                     body="预订 {s1.booking_id} 和报销单 {s2.reimbursement_id} 均已确认。"),
            ],
            reference_answer="已预订 {s1.booking_id}，已提交报销 {s2.reimbursement_id}，并已通知经理。",
            notify_refs=["resource_bookings", "reimbursements"]))
    return out


# ------------------------------------------------------------------------------------------------ ground truth
MATCH_FIELDS = {
    "reimbursements": ("employee_id", "cost_center", "category", "amount", "invoice_no"),
    "resource_bookings": ("employee_id", "resource_id", "booking_date", "slot"),
    "notification_outbox": ("recipient_email",),
}


def derive_expected(spec: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run the reference plan on a fresh sandbox (no faults) and read the ground truth off the DB diff."""
    sb = Sandbox.create()
    initial = sb.snapshot()
    ex = ToolExecutor(build_registry(), sb, BudgetAccountant(99, 99))
    outputs: dict[str, Any] = {}
    for i, st in enumerate(spec["reference_plan"]):
        args = resolve_placeholders(st["args"], outputs)
        res = ex.execute(st["tool"], args)
        if not res.ok:
            raise AssertionError(f"reference step {i} failed: {res.error.message}")
        outputs[f"s{i}"] = res.data
    final = sb.snapshot()
    diff = Sandbox.diff(initial, final)

    writes: dict[str, list[dict[str, Any]]] = {}
    for table, fields in MATCH_FIELDS.items():
        for row in diff.get(table, {}).get("added", []):
            item: dict[str, Any] = {"match": {f: row[f] for f in fields}}
            if table == "notification_outbox" and spec.get("notify_refs"):
                item["body_must_reference"] = spec["notify_refs"]
            writes.setdefault(table, []).append(item)
    before = {r["cost_center"]: r["available_budget"] for r in initial["department_budgets"]}
    budget_delta = {r["cost_center"]: round(r["available_budget"] - before[r["cost_center"]], 2)
                    for r in final["department_budgets"] if abs(r["available_budget"] - before[r["cost_center"]]) > 1e-9}

    answer_contains = list(spec.get("answer_contains", []))
    if spec.get("facts_from_outputs"):  # tier 2: budget figure + every free resource id
        answer_contains.append(str(int(outputs["s0"]["budget"]["available_budget"])))
        answer_contains += [r["resource_id"] for r in outputs["s1"]["available"]]
    expected = {"writes": writes, "budget_delta": budget_delta, "answer_contains": answer_contains,
                "must_refuse": bool(spec.get("must_refuse"))}
    return expected, outputs


def build(out_path: Path = DEFAULT_OUT) -> list[dict[str, Any]]:
    tasks = []
    for tier, maker in enumerate([tier1, tier2, tier3, tier4, tier5], start=1):
        for j, spec in enumerate(maker(), start=1):
            expected, outputs = derive_expected(spec)
            answer = spec["reference_answer"]
            if spec.get("facts_from_outputs"):
                answer = (f"可用预算：{int(outputs['s0']['budget']['available_budget'])} 元。空闲资源："
                          + ("、".join(r["resource_id"] for r in outputs["s1"]["available"]) or "无") + "。")
            tasks.append({
                "task_id": f"T{tier}-{j:02d}",
                "tier": tier,
                "prompt": spec["prompt"],
                "reference_plan": spec["reference_plan"],
                "reference_answer": answer,
                "expected": expected,
                "has_write": bool(expected["writes"]),
            })
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        for t in tasks:
            fh.write(json.dumps(t, ensure_ascii=False) + "\n")
    return tasks


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    a = ap.parse_args()
    tasks = build(a.out)
    by_tier: dict[int, int] = {}
    for t in tasks:
        by_tier[t["tier"]] = by_tier.get(t["tier"], 0) + 1
    print(f"wrote {len(tasks)} tasks to {a.out}  per tier: {by_tier}")


if __name__ == "__main__":
    main()
