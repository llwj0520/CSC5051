"""Controlled, reproducible fault injection with a pre-execution and a post-execution hook.

Reproducibility: faults are decided per *logical call* = (tool, canonical business args). A retry with the same
arguments is the same logical call, so it consumes the same fault (k consecutive failures) no matter which policy
issued it. Random draws use sha256(seed|task_id|rule_id|index), never Python's salted hash(), so all policies meet
the same fault "gates" on the same task.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from src.core.state import args_fingerprint
from src.core.types import ToolKind
from src.faults.exceptions import (
    FaultType,
    InvalidArgsError,
    PermissionDeniedError,
    RateLimitError,
    ServiceUnavailableError,
    ToolError,
    ToolTimeoutError,
)

# Faults that, once triggered, stay on for every later matching call of the task.
STICKY_FAULTS = {FaultType.PERMANENT_FORBIDDEN_403, FaultType.INVALID_ARGS_400}
MUTATING_ONLY = {FaultType.POST_EXEC_TIMEOUT, FaultType.PARTIAL_EXECUTION, FaultType.INVALID_ARGS_400,
                 FaultType.PERMANENT_FORBIDDEN_403}
READ_ONLY_ONLY = {FaultType.MALFORMED_RESPONSE}


@dataclass
class FaultRule:
    fault: FaultType
    target: str = "*"          # tool name | "MUTATING" | "READ_ONLY" | "*"
    nth: int | None = None     # scripted: fire on the n-th matching logical call (1-based)
    prob: float = 0.0          # seeded random: fire with this probability per matching logical call
    k: int = 1                 # consecutive failing attempts once fired (ignored for sticky faults)
    rule_id: str = ""

    def __post_init__(self) -> None:
        self.fault = FaultType(self.fault)
        if not self.rule_id:
            self.rule_id = f"{self.fault.value}@{self.target}"

    def matches(self, tool: str, kind: ToolKind) -> bool:
        if self.fault in MUTATING_ONLY and kind != ToolKind.MUTATING:
            return False
        if self.fault in READ_ONLY_ONLY and kind != ToolKind.READ_ONLY:
            return False
        if self.target == "*":
            return True
        if self.target in (ToolKind.MUTATING.value, ToolKind.READ_ONLY.value):
            return kind.value == self.target
        return tool == self.target


@dataclass
class FaultProfile:
    name: str
    rules: list[FaultRule] = field(default_factory=list)


@dataclass
class FaultDecision:
    pre_error: ToolError | None = None
    post_action: FaultType | None = None   # POST_EXEC_TIMEOUT | MALFORMED_RESPONSE | PARTIAL_EXECUTION
    injected: FaultType | None = None
    rule_id: str | None = None


@dataclass
class _LogicalCall:
    index: int
    pending: list[list[Any]] = field(default_factory=list)  # [rule, remaining_attempts]


def _uniform(seed: int, task_id: str, rule_id: str, idx: int) -> float:
    h = hashlib.sha256(f"{seed}|{task_id}|{rule_id}|{idx}".encode()).hexdigest()
    return int(h[:13], 16) / float(16**13)


class FaultInjector:
    def __init__(self, profile: FaultProfile, seed: int, task_id: str):
        self.profile = profile
        self.seed = seed
        self.task_id = task_id
        self._calls: dict[tuple[str, str], _LogicalCall] = {}
        self._rule_counters: dict[str, int] = {}
        self._sticky: list[FaultRule] = []
        self.history: list[dict[str, Any]] = []  # ground-truth log of injected faults

    def _fires(self, rule: FaultRule) -> bool:
        idx = self._rule_counters[rule.rule_id]
        if rule.nth is not None:
            return idx == rule.nth
        return rule.prob > 0 and _uniform(self.seed, self.task_id, rule.rule_id, idx) < rule.prob

    def decide(self, tool: str, kind: ToolKind, args: dict[str, Any] | None) -> FaultDecision:
        key = (tool, args_fingerprint(tool, args))
        lc = self._calls.get(key)
        if lc is None:  # first time we see this logical call: roll every matching rule once
            lc = _LogicalCall(index=len(self._calls) + 1)
            self._calls[key] = lc
            for rule in self.profile.rules:
                if not rule.matches(tool, kind):
                    continue
                if rule.fault in STICKY_FAULTS and rule in self._sticky:
                    continue
                self._rule_counters[rule.rule_id] = self._rule_counters.get(rule.rule_id, 0) + 1
                if self._fires(rule):
                    if rule.fault in STICKY_FAULTS:
                        self._sticky.append(rule)
                    else:
                        lc.pending.append([rule, max(1, rule.k)])

        decision = self._sticky_decision(tool, kind, args) or self._pending_decision(lc)
        if decision.injected is not None:
            self.history.append({"tool": tool, "logical_call": lc.index, "fault": decision.injected.value,
                                 "rule_id": decision.rule_id})
        return decision

    def _sticky_decision(self, tool: str, kind: ToolKind, args: dict[str, Any] | None) -> FaultDecision | None:
        for rule in self._sticky:
            if not rule.matches(tool, kind):
                continue
            if rule.fault == FaultType.PERMANENT_FORBIDDEN_403:
                return FaultDecision(pre_error=PermissionDeniedError(
                    hint="This account cannot write to the target department. Retrying will not help."),
                    injected=rule.fault, rule_id=rule.rule_id)
            if rule.fault == FaultType.INVALID_ARGS_400 and not (args or {}).get("compliance_ack"):
                return FaultDecision(pre_error=InvalidArgsError(
                    "HTTP 400: Strict gateway mode: missing required field 'compliance_ack'",
                    invalid_fields=["compliance_ack"],
                    hint="Write requests through this gateway must set compliance_ack=true, confirming the "
                         "request was checked against company policy."),
                    injected=rule.fault, rule_id=rule.rule_id)
        return None

    def _pending_decision(self, lc: _LogicalCall) -> FaultDecision:
        for entry in lc.pending:
            rule, remaining = entry
            if remaining <= 0:
                continue
            entry[1] -= 1
            f = rule.fault
            if f == FaultType.PRE_TIMEOUT:
                return FaultDecision(pre_error=ToolTimeoutError(), injected=f, rule_id=rule.rule_id)
            if f == FaultType.RATE_LIMIT_429:
                return FaultDecision(pre_error=RateLimitError(hint="Transient. Retry later."), injected=f,
                                     rule_id=rule.rule_id)
            if f == FaultType.SERVICE_UNAVAILABLE_503:
                return FaultDecision(pre_error=ServiceUnavailableError(hint="Transient. Retry later."), injected=f,
                                     rule_id=rule.rule_id)
            # post-execution faults: the tool really runs first
            return FaultDecision(post_action=f, injected=f, rule_id=rule.rule_id)
        return FaultDecision()


def garble(text: str) -> str:
    """MALFORMED_RESPONSE: truncate the JSON and append junk."""
    cut = max(8, len(text) // 2)
    return text[:cut] + "... [TRUNCATED]\x00�"
