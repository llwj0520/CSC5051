"""Single choke point for physical tool execution:

    charge B_tool -> parse/validate -> pre-hook fault -> real tool on SQLite -> post-hook fault -> JSON check

Every attempt (model call, code-level retry, TVR verification) goes through `execute`, so the tool budget
can never be bypassed. The ground-truth injected fault is logged but only the agent-visible error is returned.
"""
from __future__ import annotations

import json
import time
from typing import Any

from src.core.budget import BudgetAccountant
from src.core.state import TaskExecutionState
from src.core.types import ExecResult, ToolKind
from src.faults.exceptions import (
    FaultType,
    InternalServerError,
    InvalidArgsError,
    MalformedResponseError,
    ToolError,
    ToolTimeoutError,
)
from src.faults.injector import FaultDecision, FaultInjector, garble
from src.tools.registry import ToolRegistry
from src.tools.sandbox import Sandbox


class ToolExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        sandbox: Sandbox,
        budget: BudgetAccountant,
        injector: FaultInjector | None = None,
        logger: Any = None,
        state: TaskExecutionState | None = None,
    ):
        self.registry = registry
        self.sandbox = sandbox
        self.budget = budget
        self.injector = injector
        self.logger = logger
        self.state = state
        self.attempts = 0

    def execute(self, name: str, args: dict[str, Any] | None, *, origin: str = "model",
                parse_error: str | None = None) -> ExecResult:
        self.budget.charge_tool()  # raises BudgetExhausted -> loop terminates
        self.attempts += 1
        t0 = time.perf_counter()
        spec = self.registry.get(name)
        kind = spec.kind if spec else ToolKind.READ_ONLY
        before = self.sandbox.snapshot() if kind == ToolKind.MUTATING else None
        decision = FaultDecision()
        data: Any = None
        error: ToolError | None = None

        try:
            if parse_error is not None:
                raise InvalidArgsError(f"HTTP 400: tool arguments are not valid JSON ({parse_error})",
                                       hint="Send arguments as a single JSON object matching the tool schema.")
            if spec is None:
                raise InvalidArgsError(f"HTTP 400: unknown tool '{name}'",
                                       hint=f"Available tools: {', '.join(self.registry.names())}")
            validated = self.registry.validate(name, args or {})
            if self.injector is not None:
                decision = self.injector.decide(name, kind, args)
            if decision.pre_error is not None:
                raise decision.pre_error

            partial = decision.post_action == FaultType.PARTIAL_EXECUTION
            data = spec.func(self.sandbox, validated, partial=partial)
            if partial:  # tool without native partial support: write happened, then the connection broke
                raise InternalServerError()
            text = json.dumps(data, ensure_ascii=False)
            if decision.post_action == FaultType.POST_EXEC_TIMEOUT:
                raise ToolTimeoutError()  # identical to PRE_TIMEOUT from the agent's point of view
            if decision.post_action == FaultType.MALFORMED_RESPONSE:
                text = garble(text)
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                raise MalformedResponseError(details={"raw_preview": text[:80]}) from None
        except ToolError as e:
            error, data = e, None

        db_diff = Sandbox.diff(before, self.sandbox.snapshot()) if before is not None else {}
        result = ExecResult(tool=name, args=args, ok=error is None, data=data, error=error,
                            injected_fault=decision.injected.value if decision.injected else None,
                            origin=origin, attempt_no=self.attempts)
        if self.state is not None:
            self.state.attempts[name] += 1
            if error is not None:
                self.state.record_error(name, error.code.value, origin)
        if self.logger is not None:
            self.logger.log(
                "tool_attempt", attempt_no=self.attempts, tool=name, kind=kind.value, origin=origin, args=args,
                ok=result.ok, data=data, error=error.typed_payload() if error else None,
                injected_fault=result.injected_fault, db_diff=db_diff,
                budget={"tool_used": self.budget.tool_used, "llm_used": self.budget.llm_used},
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
            )
        return result
