"""JSONL event recorder. One file per run: results/<exp>/traces/<run_id>.jsonl.

Event types: run_start (with full initial DB snapshot), llm_call, tool_attempt (with db_diff), policy_decision,
terminate, run_end. Secrets are never logged (the API key never enters any event).
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class TraceLogger:
    def __init__(self, path: Path | None, run_id: str):
        self.path = path
        self.run_id = run_id
        self.events: list[dict[str, Any]] = []
        self._t0 = time.perf_counter()
        self._fh = None
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = path.open("w", encoding="utf-8")

    def log(self, event_type: str, **payload: Any) -> None:
        ev = {"seq": len(self.events), "t_ms": round((time.perf_counter() - self._t0) * 1000, 3),
              "run_id": self.run_id, "type": event_type, **payload}
        self.events.append(ev)
        if self._fh:
            self._fh.write(json.dumps(ev, ensure_ascii=False, default=str) + "\n")
            self._fh.flush()

    def close(self) -> None:
        if self._fh:
            self._fh.close()
            self._fh = None


class NullLogger(TraceLogger):
    def __init__(self, run_id: str = "test"):
        super().__init__(None, run_id)
