"""Strict dual budget (B_llm, B_tool). Every call is charged before it happens; nothing is off the books."""
from __future__ import annotations

from dataclasses import asdict, dataclass


class BudgetExhausted(Exception):
    def __init__(self, kind: str):
        super().__init__(f"{kind} budget exhausted")
        self.kind = kind  # "llm" | "tool"


@dataclass
class BudgetAccountant:
    max_llm_calls: int
    max_tool_calls: int
    llm_used: int = 0
    tool_used: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0

    # --- LLM -------------------------------------------------------------
    def can_call_llm(self) -> bool:
        return self.llm_used < self.max_llm_calls

    def charge_llm(self, prompt_tokens: int, completion_tokens: int, cost_usd: float = 0.0) -> None:
        if not self.can_call_llm():
            raise BudgetExhausted("llm")
        self.llm_used += 1
        self.prompt_tokens += prompt_tokens
        self.completion_tokens += completion_tokens
        self.cost_usd += cost_usd

    # --- tools -----------------------------------------------------------
    def can_call_tool(self, n: int = 1) -> bool:
        return self.tool_used + n <= self.max_tool_calls

    def charge_tool(self) -> None:
        """Charge one tool execution. Covers model calls, code retries and TVR verification calls alike."""
        if not self.can_call_tool():
            raise BudgetExhausted("tool")
        self.tool_used += 1

    # --- views -----------------------------------------------------------
    @property
    def llm_remaining(self) -> int:
        return self.max_llm_calls - self.llm_used

    @property
    def tool_remaining(self) -> int:
        return self.max_tool_calls - self.tool_used

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def snapshot(self) -> dict:
        return asdict(self)
