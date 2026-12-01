"""Deterministic offline replay of a run trace (0 API calls).

    python -m src.replay.replayer results/exp2_main/traces/<run_id>.jsonl [--db]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Iterator

from src.tools.sandbox import Sandbox, Snapshot


def load_trace(path: str | Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


class TraceReplayer:
    def __init__(self, events: list[dict[str, Any]]):
        self.events = events
        start = next((e for e in events if e["type"] == "run_start"), None)
        if start is None:
            raise ValueError("trace has no run_start event")
        self.meta = {k: v for k, v in start.items() if k != "db_snapshot"}
        self.initial_db: Snapshot = start["db_snapshot"]

    def steps(self) -> Iterator[tuple[dict[str, Any], Snapshot]]:
        """Yield (event, db_state_after_event), rebuilding DB state purely from logged diffs."""
        db = self.initial_db
        for ev in self.events:
            if ev["type"] == "tool_attempt" and ev.get("db_diff"):
                db = Sandbox.apply_diff(db, ev["db_diff"])
            yield ev, db

    def final_db(self) -> Snapshot:
        db = self.initial_db
        for _, db in self.steps():
            pass
        return db

    def render(self, show_db: bool = False) -> str:
        lines = [f"# run {self.meta.get('run_id')}  task={self.meta.get('task_id')}  policy={self.meta.get('policy')}"
                 f"  profile={self.meta.get('fault_profile')}  seed={self.meta.get('seed')}"]
        for ev, db in self.steps():
            t = ev["type"]
            if t == "llm_call":
                m = ev["message"]
                calls = [f"{c['function']['name']}({c['function']['arguments']})" for c in m.get("tool_calls") or []]
                lines.append(f"[{ev['seq']:03d}] LLM#{ev['llm_no']}: " + ("; ".join(calls) or f"ANSWER: {m.get('content')}"))
            elif t == "tool_attempt":
                status = "ok" if ev["ok"] else f"ERR {ev['error']['error_type']}"
                fault = f"  <injected {ev['injected_fault']}>" if ev.get("injected_fault") else ""
                writes = {k: len(v["added"]) for k, v in (ev.get("db_diff") or {}).items() if v.get("added")}
                lines.append(f"[{ev['seq']:03d}]   tool#{ev['attempt_no']} {ev['origin']:<12} {ev['tool']} -> {status}"
                             f"{fault}{'  +rows ' + str(writes) if writes else ''}")
            elif t == "policy_decision":
                lines.append(f"[{ev['seq']:03d}]   policy {ev.get('policy')}: {ev.get('action')} {ev.get('reason', '')}")
            elif t == "terminate":
                lines.append(f"[{ev['seq']:03d}] END {ev['reason']} {ev.get('detail', '')}")
            elif t == "run_end":
                r = ev["record"]
                lines.append(f"      success={r['success']} side_effect={r['side_effect']} duplicate={r['duplicate_action']}")
        if show_db:
            final = self.final_db()
            for table in ("reimbursements", "resource_bookings", "notification_outbox", "department_budgets"):
                lines.append(f"\n## {table}")
                lines.extend(json.dumps(r, ensure_ascii=False) for r in final[table])
        return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("trace")
    ap.add_argument("--db", action="store_true", help="print the reconstructed final DB")
    a = ap.parse_args()
    print(TraceReplayer(load_trace(a.trace)).render(show_db=a.db))


if __name__ == "__main__":
    main()
