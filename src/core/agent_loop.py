"""Minimal framework-free agent loop: one chat-completion call per turn + hand-written tool dispatch.

    while budget allows:
        response = llm.complete(messages, tools)          # 1 unit of B_llm
        if no tool_calls -> final answer, stop
        for each tool_call (sequentially):
            outcome = policy.handle_call(ctx, call)       # policy executes / retries / verifies via ToolExecutor
            append tool message; stop if policy says terminate
"""
from __future__ import annotations

import json
import time
from typing import Any

from src.core.budget import BudgetAccountant, BudgetExhausted
from src.core.llm_client import LLM, SpendCapExceeded
from src.core.types import AgentOutcome, TerminationReason, ToolCall

SYSTEM_PROMPT = """You are SafeOps-Agent, the internal operations assistant of a company's admin and finance team.
Today is 2026-11-27. All amounts are in CNY.

You can look up company policy, employee profiles and department budgets, resource availability and existing
operation records, and you can submit reimbursements, book corporate resources and send workplace notifications.

Rules:
1. Employee ids have the form EMP-NNNN. If the requester gives only digits (e.g. 1005), use EMP-1005.
2. Before any write, check the employee record and the relevant policy. Never submit a claim above the policy cap,
   never change the amount the requester asked for and never split a claim. If a request violates policy or cannot be
   done, do not write anything and explain why.
3. Do not repeat a write that has already succeeded. Send a notification only after the records it refers to exist,
   and include their real ids.
4. When a tool returns an error, read it and decide whether to fix the arguments, try another approach, or stop.
5. Finish with a short answer to the requester stating the concrete facts (amounts, ids, availability) or why you stopped."""


class AgentRunner:
    def __init__(self, llm: LLM, policy: Any, ctx: Any, budget: BudgetAccountant, logger: Any,
                 system_prompt: str = SYSTEM_PROMPT):
        self.llm = llm
        self.policy = policy
        self.ctx = ctx  # policies.base.PolicyContext
        self.budget = budget
        self.logger = logger
        self.system_prompt = system_prompt

    def run(self, user_prompt: str) -> AgentOutcome:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        tools = self.ctx.registry.openai_schemas()

        def end(reason: TerminationReason, answer: str = "", detail: str = "") -> AgentOutcome:
            self.logger.log("terminate", reason=reason.value, detail=detail, final_answer=answer,
                            budget=self.budget.snapshot())
            return AgentOutcome(final_answer=answer, termination=reason, detail=detail, messages=messages)

        while True:
            if not self.budget.can_call_llm():
                return end(TerminationReason.BUDGET_EXHAUSTED, detail="llm")
            t0 = time.perf_counter()
            try:
                resp = self.llm.complete(messages, tools)
            except SpendCapExceeded as e:
                return end(TerminationReason.SPEND_CAP, detail=str(e))
            except Exception as e:  # noqa: BLE001 - real API failure after SDK retries: not an experimental fault
                return end(TerminationReason.LLM_ERROR, detail=f"{type(e).__name__}: {e}")
            self.budget.charge_llm(resp.prompt_tokens, resp.completion_tokens, resp.cost_usd)
            msg = resp.message
            messages.append(msg)
            self.logger.log("llm_call", llm_no=self.budget.llm_used, message=msg,
                            usage={"prompt": resp.prompt_tokens, "completion": resp.completion_tokens,
                                   "cost_usd": resp.cost_usd, "cached": resp.cached},
                            latency_ms=round((time.perf_counter() - t0) * 1000, 1))

            raw_calls = msg.get("tool_calls") or []
            if not raw_calls:
                return end(TerminationReason.COMPLETED, answer=msg.get("content") or "")

            for raw in raw_calls:
                call = ToolCall.from_openai(raw)
                try:
                    outcome = self.policy.handle_call(self.ctx, call)
                except BudgetExhausted as e:
                    return end(TerminationReason.BUDGET_EXHAUSTED, detail=e.kind)
                messages.append({"role": "tool", "tool_call_id": call.id,
                                 "content": json.dumps(outcome.observation, ensure_ascii=False, default=str)})
                if outcome.terminate is not None:
                    return end(outcome.terminate, answer=outcome.final_message or "",
                               detail=self.ctx.state.fail_fast_reason or "")
