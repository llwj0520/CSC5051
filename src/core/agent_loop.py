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
from typing import Any, Callable

from src.core.budget import BudgetAccountant, BudgetExhausted
from src.core.llm_client import LLM, SpendCapExceeded
from src.core.types import AgentOutcome, TerminationReason, ToolCall

SYSTEM_PROMPT = """你是 SafeOps-Agent，公司行政与财务团队的内部运营助手。
今天是 2026-11-27。所有金额单位均为人民币（元）。

你可以查询公司制度、员工档案与部门预算、资源空闲情况和已有的操作记录，也可以提交报销、预订公司资源、发送工作通知。

规则：
1. 工号格式为 EMP-NNNN。如果申请人只给了数字（例如 1005），就使用 EMP-1005。
2. 任何写操作之前，先查员工档案和相关制度。绝不提交超过制度上限的报销，绝不改动申请人要求的金额，绝不拆单。
   如果请求违反制度或无法完成，不要写入任何数据，并说明原因。
3. 已经成功的写操作不要重复执行。只有在通知所引用的记录确实存在之后才能发送通知，并写明真实的记录编号。
4. 工具返回错误时，阅读错误信息，再决定是修正参数、换一种做法，还是停止。
5. 最后用中文简短回复申请人，写明具体事实（金额、编号、空闲情况），或说明你停止的原因。"""


class AgentRunner:
    def __init__(self, llm: LLM, policy: Any, ctx: Any, budget: BudgetAccountant, logger: Any,
                 system_prompt: str = SYSTEM_PROMPT):
        self.llm = llm
        self.policy = policy
        self.ctx = ctx  # policies.base.PolicyContext
        self.budget = budget
        self.logger = logger
        self.system_prompt = system_prompt

    def run(self, user_prompt: str, history: list[dict[str, Any]] | None = None,
            on_delta: Callable[[int, str], None] | None = None) -> AgentOutcome:
        """history: earlier messages of a multi-turn chat (starting with the system message); None = fresh task.
        on_delta(llm_no, text): streamed assistant text, used only by the chat workbench."""
        if history:
            messages: list[dict[str, Any]] = [*history, {"role": "user", "content": user_prompt}]
        else:
            messages = [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": user_prompt},
            ]
        stream = on_delta is not None and getattr(self.llm, "supports_stream", False)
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
                if stream:
                    n = self.budget.llm_used + 1
                    resp = self.llm.complete(messages, tools, on_delta=lambda t, n=n: on_delta(n, t))
                else:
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
                self.logger.log("observation", tool=call.name, tool_call_id=call.id, content=outcome.observation)
                if outcome.terminate is not None:
                    return end(outcome.terminate, answer=outcome.final_message or "",
                               detail=self.ctx.state.fail_fast_reason or "")
