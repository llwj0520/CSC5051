"""Per-task execution state: attempt counters, error history, bad-argument fingerprints, recovery counters."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

# Fields that do not change the business meaning of a call.
NON_BUSINESS_FIELDS = ("request_id", "compliance_ack")


def canonical_args(args: dict[str, Any] | None, exclude: tuple[str, ...] = NON_BUSINESS_FIELDS) -> str:
    if args is None:
        return "<unparseable>"
    clean = {k: v for k, v in args.items() if k not in exclude}
    return json.dumps(clean, sort_keys=True, ensure_ascii=False, default=str)


def args_fingerprint(tool: str, args: dict[str, Any] | None) -> str:
    """Identity of a *logical* call (fault injector): a retry that only adds request_id / compliance_ack is the same call."""
    return hashlib.sha1(f"{tool}|{canonical_args(args)}".encode()).hexdigest()


def repair_fingerprint(tool: str, args: dict[str, Any] | None) -> str:
    """Identity used by the "same rejected arguments again" guard (B3, TVR). Unlike args_fingerprint it keeps
    compliance_ack: adding it is exactly the repair a strict-gateway 400 asks for. request_id is still ignored,
    since TVR+Idem injects it itself and changing it alone repairs nothing."""
    return hashlib.sha1(f"{tool}|{canonical_args(args, exclude=('request_id',))}".encode()).hexdigest()


@dataclass
class TaskExecutionState:
    task_id: str
    attempts: Counter = field(default_factory=Counter)          # tool -> physical attempts
    error_history: list[dict[str, Any]] = field(default_factory=list)
    bad_arg_fps: set[str] = field(default_factory=set)          # fingerprints rejected with 400/422/404
    repair_counts: Counter = field(default_factory=Counter)     # tool -> errors fed back for repair
    recovery: Counter = field(default_factory=Counter)          # direct_retries, verifications, verify_hits, ...
    completed_writes: list[dict[str, Any]] = field(default_factory=list)
    fail_fast_reason: str | None = None

    def bump(self, key: str, n: int = 1) -> None:
        self.recovery[key] += n

    def record_error(self, tool: str, code: str, origin: str) -> None:
        self.error_history.append({"tool": tool, "code": code, "origin": origin})

    def summary(self) -> dict[str, Any]:
        return {
            "attempts": dict(self.attempts),
            "errors": len(self.error_history),
            "recovery": dict(self.recovery),
            "completed_writes": self.completed_writes,
            "fail_fast_reason": self.fail_fast_reason,
        }
