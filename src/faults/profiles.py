"""Named fault profiles referenced from experiment YAML configs.

Spec forms accepted by `build_profile`:
    "none" | "mixed_realistic"
    {"name": "mixed_realistic", "p": 0.3, "k": 2}                  # exp4 intensity sweep
    {"name": "single", "fault": "RATE_LIMIT_429", "k": 1}          # exp3 fault-type matrix
    {"name": "write_side_effects", "fault": "POST_EXEC_TIMEOUT"}   # exp6
    {"name": "custom", "rules": [{"fault": ..., "target": ..., "nth"|"prob": ..., "k": ...}, ...]}
"""
from __future__ import annotations

from typing import Any

from src.faults.exceptions import FaultType
from src.faults.injector import FaultProfile, FaultRule

# Default target for single-fault scenarios.
_SINGLE_TARGET = {
    FaultType.PRE_TIMEOUT: "*",
    FaultType.RATE_LIMIT_429: "*",
    FaultType.SERVICE_UNAVAILABLE_503: "*",
    FaultType.INVALID_ARGS_400: "MUTATING",
    FaultType.MALFORMED_RESPONSE: "READ_ONLY",
    FaultType.PERMANENT_FORBIDDEN_403: "MUTATING",
    FaultType.POST_EXEC_TIMEOUT: "MUTATING",
    FaultType.PARTIAL_EXECUTION: "MUTATING",
}


def _mixed(p: float | None = None, k: int = 1) -> list[FaultRule]:
    def pr(default: float) -> float:
        return default if p is None else p

    return [
        FaultRule(FaultType.PERMANENT_FORBIDDEN_403, "MUTATING", prob=0.05),
        FaultRule(FaultType.INVALID_ARGS_400, "MUTATING", prob=0.10),
        FaultRule(FaultType.RATE_LIMIT_429, "*", prob=pr(0.10), k=k),
        FaultRule(FaultType.SERVICE_UNAVAILABLE_503, "*", prob=pr(0.05), k=k),
        FaultRule(FaultType.PRE_TIMEOUT, "*", prob=pr(0.08), k=k),
        FaultRule(FaultType.MALFORMED_RESPONSE, "READ_ONLY", prob=pr(0.08), k=k),
        FaultRule(FaultType.POST_EXEC_TIMEOUT, "MUTATING", prob=pr(0.25), k=1),
        FaultRule(FaultType.PARTIAL_EXECUTION, "MUTATING", prob=pr(0.05) / 2, k=1),
    ]


def build_profile(spec: str | dict[str, Any] | None) -> FaultProfile:
    if spec is None or spec in ("none", "clean"):
        return FaultProfile("none", [])
    if isinstance(spec, str):
        spec = {"name": spec}
    name = spec["name"]

    if name == "mixed_realistic":
        p, k = spec.get("p"), int(spec.get("k", 1))
        label = "mixed_realistic" if p is None and k == 1 else f"mixed_p{p}_k{k}"
        return FaultProfile(label, _mixed(p, k))

    if name in ("single", "write_side_effects"):
        fault = FaultType(spec["fault"])
        target = spec.get("target", _SINGLE_TARGET[fault])
        rule = FaultRule(fault, target, nth=int(spec.get("nth", 1)), k=int(spec.get("k", 1)))
        return FaultProfile(f"{name}_{fault.value}_k{rule.k}", [rule])

    if name == "custom":
        rules = [FaultRule(**r) for r in spec["rules"]]
        return FaultProfile(spec.get("label", "custom"), rules)

    raise ValueError(f"unknown fault profile: {spec!r}")
