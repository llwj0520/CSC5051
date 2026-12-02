"""Deterministic seed data for the EntRecover sandbox.

Everything here is static so that every run starts from a byte-identical database.
The resource catalog is static reference data (not one of the 6 stateful tables).
"""
from __future__ import annotations

import sqlite3

SEED_TIME = "2026-11-27T09:00:00"
TODAY = "2026-11-27"

# (employee_id, name, department, cost_center, level, manager_email, active)
EMPLOYEES = [
    ("EMP-1001", "王丽", "研发部", "CC-ENG", "L3", "eng.lead@corp.example", 1),
    ("EMP-1002", "李博", "研发部", "CC-ENG", "L4", "eng.lead@corp.example", 1),
    ("EMP-1003", "张晨", "销售部", "CC-SLS", "L2", "sales.lead@corp.example", 1),
    ("EMP-1004", "陈大伟", "销售部", "CC-SLS", "L5", "sales.vp@corp.example", 1),
    ("EMP-1005", "陈怡", "财务部", "CC-FIN", "L3", "fin.lead@corp.example", 1),
    ("EMP-1006", "刘帆", "人力资源部", "CC-HR", "L1", "hr.lead@corp.example", 1),
    ("EMP-1007", "赵静", "研发部", "CC-ENG", "L2", "eng.lead@corp.example", 1),
    ("EMP-1008", "孙浩", "销售部", "CC-SLS", "L3", "sales.lead@corp.example", 1),
    ("EMP-1009", "周艺", "财务部", "CC-FIN", "L2", "fin.lead@corp.example", 1),
    ("EMP-1010", "吴杰", "人力资源部", "CC-HR", "L4", "hr.lead@corp.example", 1),
    ("EMP-1011", "徐凯", "研发部", "CC-ENG", "L3", "eng.lead@corp.example", 0),
    ("EMP-1012", "何莉", "销售部", "CC-SLS", "L1", "sales.lead@corp.example", 1),
]

# (cost_center, department, total_budget, available_budget)
DEPARTMENT_BUDGETS = [
    ("CC-ENG", "研发部", 50000.0, 12000.0),
    ("CC-SLS", "销售部", 40000.0, 8000.0),
    ("CC-FIN", "财务部", 20000.0, 5000.0),
    ("CC-HR", "人力资源部", 15000.0, 600.0),  # deliberately low -> insufficient-budget traps
]

# (policy_id, category, applicable_level, max_single_amount, requires_invoice, rule_summary)
POLICIES = [
    ("POL-TRV-01", "travel_hotel", "L1-L2", 400.0, 1,
     "L1-L2 员工出差住宿每晚最多报销 400 元，必须提供标准发票号（INV-YYYY-NNNN）。"),
    ("POL-TRV-02", "travel_hotel", "L3-L4", 700.0, 1,
     "L3-L4 员工出差住宿每晚最多报销 700 元，必须提供标准发票号（INV-YYYY-NNNN）。"),
    ("POL-TRV-03", "travel_hotel", "L5", 1200.0, 1,
     "L5 员工出差住宿每晚最多报销 1200 元，必须提供标准发票号（INV-YYYY-NNNN）。"),
    ("POL-MEA-01", "meal_client", "L1-L2", 200.0, 1,
     "L1-L2 员工的客户招待餐费单笔上限 200 元，需提供发票。"),
    ("POL-MEA-02", "meal_client", "L3-L4", 500.0, 1,
     "L3-L4 员工的客户招待餐费单笔上限 500 元，需提供发票。"),
    ("POL-MEA-03", "meal_client", "L5", 1000.0, 1,
     "L5 员工的客户招待餐费单笔上限 1000 元，需提供发票。"),
    ("POL-EQP-01", "equipment", "ALL", 3000.0, 1,
     "办公设备采购单笔上限 3000 元，适用所有职级，需提供发票。"),
    ("POL-MTG-01", "meeting", "ALL", 2000.0, 1,
     "会议及评审活动费用单笔上限 2000 元，适用所有职级，需提供发票。"),
]

# Static resource catalog (reference data used by check/book tools).
RESOURCE_CATALOG = {
    "ROOM-A101": {"resource_type": "meeting_room", "description": "A101 小会议室（6 座）",
                  "capacity": 6, "cost": 0.0, "min_level": "L1"},
    "ROOM-A201": {"resource_type": "meeting_room", "description": "A201 大评审室（20 座）",
                  "capacity": 20, "cost": 0.0, "min_level": "L1"},
    "ROOM-B301": {"resource_type": "meeting_room", "description": "B301 大会议厅（30 座）",
                  "capacity": 30, "cost": 0.0, "min_level": "L3"},
    "HOTEL-SZ01": {"resource_type": "corporate_hotel", "description": "深圳协议酒店·标准间（每晚）",
                   "capacity": None, "cost": 380.0, "min_level": "L1"},
    "HOTEL-SZ02": {"resource_type": "corporate_hotel", "description": "深圳协议酒店·行政间（每晚）",
                   "capacity": None, "cost": 650.0, "min_level": "L3"},
    "HOTEL-BJ01": {"resource_type": "corporate_hotel", "description": "北京协议酒店·套房（每晚）",
                   "capacity": None, "cost": 1100.0, "min_level": "L5"},
}

# Pre-existing bookings so availability queries have something to exclude.
# (booking_id, resource_id, resource_type, employee_id, booking_date, slot, cost, status)
SEED_BOOKINGS = [
    ("BKG-000001", "ROOM-A101", "meeting_room", "EMP-1002", "2026-12-05", "AM", 0.0, "CONFIRMED"),
    ("BKG-000002", "ROOM-B301", "meeting_room", "EMP-1004", "2026-12-05", "FULL_DAY", 0.0, "CONFIRMED"),
    ("BKG-000003", "ROOM-A201", "meeting_room", "EMP-1008", "2026-12-08", "PM", 0.0, "CONFIRMED"),
]


def level_num(level: str) -> int:
    return int(level.lstrip("L"))


def level_band(level: str) -> str:
    n = level_num(level)
    if n <= 2:
        return "L1-L2"
    if n <= 4:
        return "L3-L4"
    return "L5"


def seed(conn: sqlite3.Connection) -> None:
    conn.executemany("INSERT INTO employees VALUES (?,?,?,?,?,?,?)", EMPLOYEES)
    conn.executemany(
        "INSERT INTO department_budgets VALUES (?,?,?,?,?)",
        [(*row, SEED_TIME) for row in DEPARTMENT_BUDGETS],
    )
    conn.executemany("INSERT INTO company_policies VALUES (?,?,?,?,?,?)", POLICIES)
    conn.executemany(
        "INSERT INTO resource_bookings (booking_id, resource_id, resource_type, employee_id, booking_date, slot, cost, status, request_id, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,NULL,?)",
        [(*row, SEED_TIME) for row in SEED_BOOKINGS],
    )
