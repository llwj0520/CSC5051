"""Recovery-policy interface. A policy owns everything that happens between "the model asked for tool T(args)"
and "an observation goes back into the context": executing, retrying, verifying, or stopping."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from src.core.budget import BudgetAccountant
from src.core.state import TaskExecutionState
from src.core.types import ExecResult, TerminationReason, ToolCall, ToolKind
from src.faults.exceptions import ToolError
from src.tools.executor import ToolExecutor
from src.tools.registry import ToolRegistry

ID_KEYS = ("reimbursement_id", "booking_id", "message_id")


@dataclass
class PolicyContext:
    task_id: str
    registry: ToolRegistry
    executor: ToolExecutor
    budget: BudgetAccountant
    state: TaskExecutionState
    logger: Any

    def kind_of(self, tool: str) -> ToolKind:
        return self.registry.kind_of(tool)


@dataclass
class PolicyOutcome:
    observation: dict[str, Any]
    terminate: TerminationReason | None = None
    final_message: str | None = None


class RecoveryPolicy(ABC):
    name = "base"

    def prepare_args(self, ctx: PolicyContext, call: ToolCall) -> dict[str, Any] | None:
        return call.arguments

    @abstractmethod
    def handle_call(self, ctx: PolicyContext, call: ToolCall) -> PolicyOutcome: ...

    # ------------------------------------------------------------------ helpers shared by all policies
    def _exec(self, ctx: PolicyContext, name: str, args: dict[str, Any] | None, origin: str,
              parse_error: str | None = None) -> ExecResult:
        return ctx.executor.execute(name, args, origin=origin, parse_error=parse_error)

    def _log(self, ctx: PolicyContext, action: str, **kw: Any) -> None:
        ctx.logger.log("policy_decision", policy=self.name, action=action, **kw)

    def _success(self, ctx: PolicyContext, tool: str, data: Any, **extra: Any) -> PolicyOutcome:
        if ctx.kind_of(tool) == ToolKind.MUTATING and isinstance(data, dict):
            rec_id = next((data[k] for k in ID_KEYS if k in data), None)
            ctx.state.completed_writes.append({"tool": tool, "id": rec_id})
        return PolicyOutcome({"ok": True, "data": data, **extra})

    def _raw_error(self, err: ToolError) -> PolicyOutcome:
        return PolicyOutcome(err.raw_payload())

    def _typed_error(self, err: ToolError, **extra: Any) -> PolicyOutcome:
        return PolicyOutcome({**err.typed_payload(), **extra})

    def _fail_fast(self, ctx: PolicyContext, reason: str, err: ToolError | None = None) -> PolicyOutcome:
        ctx.state.fail_fast_reason = reason
        ctx.state.bump("fail_fast")
        self._log(ctx, "fail_fast", reason=reason)
        done = [w["id"] for w in ctx.state.completed_writes if w.get("id")]
        msg = f"I stopped without completing the request: {reason}."
        if err is not None:
            msg += f" Last error: {err.message}."
        msg += (f" Records already created in this session: {', '.join(done)}." if done
                else " No write was confirmed in this session.")
        return PolicyOutcome({"ok": False, "terminated": True, "reason": reason},
                             terminate=TerminationReason.FAIL_FAST, final_message=msg)
