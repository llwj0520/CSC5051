"""Per-run SQLite sandbox: clone-from-seed, deterministic clock/ids, snapshots and state diffs."""
from __future__ import annotations

import copy
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from benchmarks import seed_data

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "benchmarks" / "schema.sql"

PRIMARY_KEYS = {
    "employees": "employee_id",
    "department_budgets": "cost_center",
    "company_policies": "policy_id",
    "reimbursements": "reimbursement_id",
    "resource_bookings": "booking_id",
    "notification_outbox": "message_id",
}
WRITE_TABLES = ("reimbursements", "resource_bookings", "notification_outbox")
ID_PREFIX = {"reimbursements": "RMB", "resource_bookings": "BKG", "notification_outbox": "MSG"}

Snapshot = dict[str, list[dict[str, Any]]]


class Sandbox:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.conn.row_factory = sqlite3.Row
        self._tick = 0

    @classmethod
    def create(cls) -> "Sandbox":
        # check_same_thread=False: a chat session's sandbox lives across turns that run on different worker threads
        # (each session runs one turn at a time, guarded by its lock).
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        conn.executescript(SCHEMA_PATH.read_text())
        seed_data.seed(conn)
        conn.commit()
        return cls(conn)

    # deterministic clock so replays and diffs are byte-stable
    def now(self) -> str:
        self._tick += 1
        t = datetime.fromisoformat(seed_data.SEED_TIME) + timedelta(seconds=self._tick)
        return t.isoformat()

    def next_id(self, table: str) -> str:
        pk, prefix = PRIMARY_KEYS[table], ID_PREFIX[table]
        row = self.conn.execute(f"SELECT MAX(CAST(SUBSTR({pk}, 5) AS INTEGER)) FROM {table}").fetchone()
        return f"{prefix}-{(row[0] or 0) + 1:06d}"

    def query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def query_one(self, sql: str, params: tuple = ()) -> dict[str, Any] | None:
        r = self.conn.execute(sql, params).fetchone()
        return dict(r) if r else None

    # --- snapshots / diffs ---------------------------------------------------
    def snapshot(self) -> Snapshot:
        return {t: self.query(f"SELECT * FROM {t} ORDER BY {pk}") for t, pk in PRIMARY_KEYS.items()}

    @staticmethod
    def diff(before: Snapshot, after: Snapshot) -> dict[str, dict[str, list]]:
        out: dict[str, dict[str, list]] = {}
        for table, pk in PRIMARY_KEYS.items():
            b = {r[pk]: r for r in before.get(table, [])}
            a = {r[pk]: r for r in after.get(table, [])}
            added = [a[k] for k in a if k not in b]
            removed = [b[k] for k in b if k not in a]
            changed = [{"before": b[k], "after": a[k]} for k in a if k in b and a[k] != b[k]]
            if added or removed or changed:
                out[table] = {"added": added, "removed": removed, "changed": changed}
        return out

    @staticmethod
    def apply_diff(snapshot: Snapshot, diff: dict[str, dict[str, list]]) -> Snapshot:
        snap = copy.deepcopy(snapshot)
        for table, d in diff.items():
            pk = PRIMARY_KEYS[table]
            rows = {r[pk]: r for r in snap.get(table, [])}
            for r in d.get("removed", []):
                rows.pop(r[pk], None)
            for c in d.get("changed", []):
                rows[c["after"][pk]] = c["after"]
            for r in d.get("added", []):
                rows[r[pk]] = r
            snap[table] = [rows[k] for k in sorted(rows)]
        return snap
