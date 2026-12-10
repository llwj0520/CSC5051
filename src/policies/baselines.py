"""Baselines B0-B3 (PROJECT_PLAN §5.4)."""
from __future__ import annotations

from src.core.state import repair_fingerprint
from src.core.types import TerminationReason, ToolCall
from src.faults.exceptions import PERMANENT_CODES, REPAIRABLE_CODES
from src.policies.base import PolicyContext, PolicyOutcome, RecoveryPolicy


class NoRecovery(RecoveryPolicy):
    """B0: any tool error (incl. malformed output) ends the episode."""

    name = "B0"

    def handle_call(self, ctx: PolicyContext, call: ToolCall) -> PolicyOutcome:
        res = self._exec(ctx, call.name, call.arguments, "model", call.parse_error)
        if res.ok:
            return self._success(ctx, call.name, res.data)
        self._log(ctx, "abort", error=res.error.code.value)
        out = self._raw_error(res.error)
        out.terminate = TerminationReason.ABORTED_ON_ERROR
        out.final_message = f"工具报错，已放弃执行：{res.error.message}"
        return out


class SimpleRetry(RecoveryPolicy):
    """B1: retry the identical call in code up to k_max times, then hand the raw error text to the model."""

    name = "B1"

    def __init__(self, k_max: int = 2):
        self.k_max = k_max

    def handle_call(self, ctx: PolicyContext, call: ToolCall) -> PolicyOutcome:
        res = self._exec(ctx, call.name, call.arguments, "model", call.parse_error)
        retries = 0
        while not res.ok and retries < self.k_max:
            retries += 1
            ctx.state.bump("direct_retries")
            self._log(ctx, "direct_retry", tool=call.name, n=retries, error=res.error.code.value)
            res = self._exec(ctx, call.name, call.arguments, "direct_retry", call.parse_error)
        if res.ok:
            return self._success(ctx, call.name, res.data)
        return self._raw_error(res.error)


class TypedErrorFeedback(RecoveryPolicy):
    """B2: never retry in code; give the model a typed diagnostic and let it decide."""

    name = "B2"

    def handle_call(self, ctx: PolicyContext, call: ToolCall) -> PolicyOutcome:
        res = self._exec(ctx, call.name, call.arguments, "model", call.parse_error)
        if res.ok:
            return self._success(ctx, call.name, res.data)
        ctx.state.bump("model_feedback")
        return self._typed_error(res.error)


class BoundedRepair(RecoveryPolicy):
    """B3: B2 + (a) stop on permanent errors, (b) per-tool repair cap r_max, (c) block resubmission of rejected args.

    Still assumes "error => nothing happened", so a POST_EXEC_TIMEOUT followed by a model re-call duplicates the write.
    """

    name = "B3"

    def __init__(self, r_max: int = 2):
        self.r_max = r_max

    def handle_call(self, ctx: PolicyContext, call: ToolCall) -> PolicyOutcome:
        fp = repair_fingerprint(call.name, call.arguments)
        if fp in ctx.state.bad_arg_fps:
            ctx.state.bump("intercepts")
            return self._fail_fast(ctx, f"模型再次提交了 {call.name} 已被拒绝过的同一组参数")

        res = self._exec(ctx, call.name, call.arguments, "model", call.parse_error)
        if res.ok:
            return self._success(ctx, call.name, res.data)
        err = res.error
        if err.code in PERMANENT_CODES:
            return self._fail_fast(ctx, f"{call.name} 返回永久性错误", err)
        if err.code in REPAIRABLE_CODES:
            ctx.state.bad_arg_fps.add(fp)
        ctx.state.repair_counts[call.name] += 1
        if ctx.state.repair_counts[call.name] > self.r_max:
            return self._fail_fast(ctx, f"{call.name} 的修复次数已达上限（{self.r_max}）", err)
        ctx.state.bump("model_feedback")
        return self._typed_error(err, repair_attempts_left=self.r_max - ctx.state.repair_counts[call.name])
