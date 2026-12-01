"""Proposed method: TVR - Triage-and-Verify Recovery (PROJECT_PLAN §5.4).

Components (each can be switched off for the ablation in exp5):
  M1 triage     : route errors by type.
                  channel A - 429/503, or timeout/malformed on a READ-ONLY tool -> retry in code (<= retry_cap), 0 LLM calls
                  channel B - 400/404/422 -> typed feedback to the model (<= repair_cap) + block resubmitted bad args
  M2 verify     : timeout / 500 on a MUTATING tool = state unknown. Call query_operation_records first (+1 B_tool),
                  reconcile if the write already landed, otherwise retry the write once.
  M3 fail-fast  : stop on 403/501, when the tool/LLM budget cannot finish a repair loop, or when retries are exhausted.
  M4 idempotency: (off by default) attach request_id = sha1(task|tool|business keys) to every write.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from src.core.state import args_fingerprint
from src.core.types import ExecResult, ToolCall, ToolKind
from src.faults.exceptions import (
    PERMANENT_CODES,
    REPAIRABLE_CODES,
    TRANSIENT_CODES,
    UNCERTAIN_CODES,
    ErrorCode,
    ToolError,
)
from src.policies.base import PolicyContext, PolicyOutcome, RecoveryPolicy

PERMANENT, TRANSIENT, UNCERTAIN_WRITE, REPAIRABLE, OTHER = "PERMANENT", "TRANSIENT", "UNCERTAIN_WRITE", "REPAIRABLE", "OTHER"


def triage(err: ToolError, kind: ToolKind) -> str:
    if err.code in PERMANENT_CODES:
        return PERMANENT
    if err.code in TRANSIENT_CODES:  # pre-execution by construction: safe to resend
        return TRANSIENT
    if err.code in UNCERTAIN_CODES or err.code == ErrorCode.MALFORMED_RESPONSE:
        return UNCERTAIN_WRITE if kind == ToolKind.MUTATING else TRANSIENT
    if err.code in REPAIRABLE_CODES:
        return REPAIRABLE
    return OTHER


class TVRPolicy(RecoveryPolicy):
    def __init__(self, triage: bool = True, verify: bool = True, fail_fast: bool = True, idempotency: bool = False,
                 retry_cap: int = 2, repair_cap: int = 2, max_verify_cycles: int = 2, name: str = "TVR"):
        self.m1, self.m2, self.m3, self.m4 = triage, verify, fail_fast, idempotency
        self.retry_cap, self.repair_cap, self.max_verify_cycles = retry_cap, repair_cap, max_verify_cycles
        self.name = name

    # ------------------------------------------------------------------ M4
    def prepare_args(self, ctx: PolicyContext, call: ToolCall) -> dict[str, Any] | None:
        args = call.arguments
        spec = ctx.registry.get(call.name)
        if not (self.m4 and args is not None and spec and spec.kind == ToolKind.MUTATING and spec.supports_idempotency):
            return args
        keys = {k: args.get(k) for k in spec.business_keys}
        rid = hashlib.sha1(f"{ctx.task_id}|{call.name}|{json.dumps(keys, sort_keys=True, default=str)}".encode()).hexdigest()
        return {**args, "request_id": f"req-{rid[:24]}"}

    # ------------------------------------------------------------------ entry
    def handle_call(self, ctx: PolicyContext, call: ToolCall) -> PolicyOutcome:
        args = self.prepare_args(ctx, call)
        fp = args_fingerprint(call.name, args)
        if self.m1 and fp in ctx.state.bad_arg_fps:
            ctx.state.bump("intercepts")
            return self._fail_fast(ctx, f"the model resubmitted arguments already rejected for {call.name}")
        res = self._exec(ctx, call.name, args, "model", call.parse_error)
        return self._recover(ctx, call, args, fp, res)

    # ------------------------------------------------------------------ routing
    def _recover(self, ctx: PolicyContext, call: ToolCall, args: dict[str, Any] | None, fp: str,
                 res: ExecResult) -> PolicyOutcome:
        direct_retries = 0
        while True:
            if res.ok:
                return self._success(ctx, call.name, res.data)
            err = res.error
            cls = triage(err, ctx.kind_of(call.name))
            self._log(ctx, "triage", tool=call.name, error=err.code.value, route=cls)

            if cls == PERMANENT and self.m3:
                return self._fail_fast(ctx, f"permanent error from {call.name}", err)

            if cls == UNCERTAIN_WRITE and self.m2:
                return self._verify_then_retry(ctx, call, args)

            if cls == TRANSIENT and self.m1:
                if direct_retries < self.retry_cap:
                    if self.m3 and not ctx.budget.can_call_tool():
                        return self._fail_fast(ctx, "tool budget exhausted before a retry could run", err)
                    direct_retries += 1
                    ctx.state.bump("direct_retries")
                    self._log(ctx, "direct_retry", tool=call.name, n=direct_retries)
                    res = self._exec(ctx, call.name, args, "direct_retry", call.parse_error)
                    continue
                if self.m3:
                    return self._fail_fast(ctx, f"transient fault on {call.name} persisted after {self.retry_cap} retries", err)
                return self._feedback(ctx, err)

            if cls == REPAIRABLE and self.m1:
                ctx.state.bad_arg_fps.add(fp)
                ctx.state.repair_counts[call.name] += 1
                if ctx.state.repair_counts[call.name] > self.repair_cap:
                    return self._fail_fast(ctx, f"repair limit ({self.repair_cap}) reached for {call.name}", err)
                return self._feedback(ctx, err, repair_attempts_left=self.repair_cap - ctx.state.repair_counts[call.name])

            return self._feedback(ctx, err)

    def _feedback(self, ctx: PolicyContext, err: ToolError, **extra: Any) -> PolicyOutcome:
        if self.m3 and ctx.budget.llm_remaining <= 0:
            return self._fail_fast(ctx, "no LLM budget left to act on the error", err)
        ctx.state.bump("model_feedback")
        return self._typed_error(err, **extra)

    # ------------------------------------------------------------------ M2
    def _verify_then_retry(self, ctx: PolicyContext, call: ToolCall, args: dict[str, Any] | None) -> PolicyOutcome:
        spec = ctx.registry.get(call.name)
        if spec is None or spec.verify is None or args is None:
            return self._feedback(ctx, ToolError("write outcome unknown and no verifier is available"))
        query_args, match = spec.verify(args)
        last_err: ToolError | None = None

        for cycle in range(self.max_verify_cycles):
            if self.m3 and not ctx.budget.can_call_tool():
                return self._fail_fast(ctx, f"cannot verify {call.name}: tool budget exhausted", last_err)
            ctx.state.bump("verifications")
            self._log(ctx, "verify", tool=call.name, cycle=cycle, query=query_args)
            vres = self._exec(ctx, "query_operation_records", query_args, "verify")
            if not vres.ok and self.m1 and vres.error.code in TRANSIENT_CODES | UNCERTAIN_CODES | {ErrorCode.MALFORMED_RESPONSE}:
                if not self.m3 or ctx.budget.can_call_tool():
                    ctx.state.bump("direct_retries")
                    vres = self._exec(ctx, "query_operation_records", query_args, "verify")
            if not vres.ok:
                return self._fail_fast(ctx, f"state of {call.name} is unknown and verification failed", vres.error)

            matched = [r for r in vres.data.get("records", []) if match(r)]
            landed = [r for r in matched if r.get("status") != "PARTIAL"]
            if landed:
                ctx.state.bump("verify_hits")
                self._log(ctx, "reconcile", tool=call.name, record=landed[0])
                return self._success(ctx, call.name, landed[0], recovered_via="verify_before_retry",
                                     note="The earlier call timed out but the record exists; it was not resubmitted.")
            if matched:  # half-written record: never blind-retry on top of dirty state
                return self._fail_fast(ctx, f"{call.name} left a partially written record "
                                            f"{next(iter(matched[0].values()))}; manual reconciliation required")

            if self.m3 and not ctx.budget.can_call_tool():
                return self._fail_fast(ctx, f"{call.name} did not land and no tool budget is left to resend it")
            ctx.state.bump("safe_retries")
            self._log(ctx, "safe_retry", tool=call.name)
            res = self._exec(ctx, call.name, args, "safe_retry")
            if res.ok:
                return self._success(ctx, call.name, res.data)
            last_err = res.error
            if triage(last_err, ToolKind.MUTATING) != UNCERTAIN_WRITE:
                if last_err.code in PERMANENT_CODES and self.m3:
                    return self._fail_fast(ctx, f"permanent error from {call.name}", last_err)
                return self._feedback(ctx, last_err)
        return self._fail_fast(ctx, f"{call.name} kept timing out after verification", last_err)
