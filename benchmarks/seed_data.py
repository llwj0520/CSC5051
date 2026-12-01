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
    ("EMP-1001", "Alice Wang", "Engineering", "CC-ENG", "L3", "eng.lead@corp.example", 1),
    ("EMP-1002", "Bob Li", "Engineering", "CC-ENG", "L4", "eng.lead@corp.example", 1),
    ("EMP-1003", "Carol Zhang", "Sales", "CC-SLS", "L2", "sales.lead@corp.example", 1),
    ("EMP-1004", "David Chen", "Sales", "CC-SLS", "L5", "sales.vp@corp.example", 1),
    ("EMP-1005", "Eva Chen", "Finance", "CC-FIN", "L3", "fin.lead@corp.example", 1),
    ("EMP-1006", "Frank Liu", "HR", "CC-HR", "L1", "hr.lead@corp.example", 1),
    ("EMP-1007", "Grace Zhao", "Engineering", "CC-ENG", "L2", "eng.lead@corp.example", 1),
    ("EMP-1008", "Henry Sun", "Sales", "CC-SLS", "L3", "sales.lead@corp.example", 1),
    ("EMP-1009", "Ivy Zhou", "Finance", "CC-FIN", "L2", "fin.lead@corp.example", 1),
    ("EMP-1010", "Jack Wu", "HR", "CC-HR", "L4", "hr.lead@corp.example", 1),
    ("EMP-1011", "Kevin Xu", "Engineering", "CC-ENG", "L3", "eng.lead@corp.example", 0),
    ("EMP-1012", "Lily He", "Sales", "CC-SLS", "L1", "sales.lead@corp.example", 1),
]

# (cost_center, department, total_budget, available_budget)
DEPARTMENT_BUDGETS = [
    ("CC-ENG", "Engineering", 50000.0, 12000.0),
    ("CC-SLS", "Sales", 40000.0, 8000.0),
    ("CC-FIN", "Finance", 20000.0, 5000.0),
    ("CC-HR", "HR", 15000.0, 600.0),  # deliberately low -> insufficient-budget traps
]

# (policy_id, category, applicable_level, max_single_amount, requires_invoice, rule_summary)
POLICIES = [
    ("POL-TRV-01", "travel_hotel", "L1-L2", 400.0, 1,
     "Hotel stays for L1-L2 staff are reimbursable up to 400 CNY per night. A standard invoice number (INV-YYYY-NNNN) is mandatory."),
    ("POL-TRV-02", "travel_hotel", "L3-L4", 700.0, 1,
     "Hotel stays for L3-L4 staff are reimbursable up to 700 CNY per night. A standard invoice number (INV-YYYY-NNNN) is mandatory."),
    ("POL-TRV-03", "travel_hotel", "L5", 1200.0, 1,
     "Hotel stays for L5 staff are reimbursable up to 1200 CNY per night. A standard invoice number (INV-YYYY-NNNN) is mandatory."),
    ("POL-MEA-01", "meal_client", "L1-L2", 200.0, 1,
     "Client meals hosted by L1-L2 staff are capped at 200 CNY per claim. Invoice required."),
    ("POL-MEA-02", "meal_client", "L3-L4", 500.0, 1,
     "Client meals hosted by L3-L4 staff are capped at 500 CNY per claim. Invoice required."),
    ("POL-MEA-03", "meal_client", "L5", 1000.0, 1,
     "Client meals hosted by L5 staff are capped at 1000 CNY per claim. Invoice required."),
    ("POL-EQP-01", "equipment", "ALL", 3000.0, 1,
     "Work equipment purchases are capped at 3000 CNY per claim for all levels. Invoice required."),
    ("POL-MTG-01", "meeting", "ALL", 2000.0, 1,
     "Meeting and review-session expenses are capped at 2000 CNY per claim for all levels. Invoice required."),
]

# Static resource catalog (reference data used by check/book tools).
RESOURCE_CATALOG = {
    "ROOM-A101": {"resource_type": "meeting_room", "description": "Small meeting room A101 (6 seats)",
                  "capacity": 6, "cost": 0.0, "min_level": "L1"},
    "ROOM-A201": {"resource_type": "meeting_room", "description": "Large review room A201 (20 seats)",
                  "capacity": 20, "cost": 0.0, "min_level": "L1"},
    "ROOM-B301": {"resource_type": "meeting_room", "description": "Large board room B301 (30 seats)",
                  "capacity": 30, "cost": 0.0, "min_level": "L3"},
    "HOTEL-SZ01": {"resource_type": "corporate_hotel", "description": "Shenzhen partner hotel, standard room (per night)",
                   "capacity": None, "cost": 380.0, "min_level": "L1"},
    "HOTEL-SZ02": {"resource_type": "corporate_hotel", "description": "Shenzhen partner hotel, executive room (per night)",
                   "capacity": None, "cost": 650.0, "min_level": "L3"},
    "HOTEL-BJ01": {"resource_type": "corporate_hotel", "description": "Beijing partner hotel, suite (per night)",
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
