"""Shared plain-data types used across core / tools / policies / harness."""
from __future__ import annotations

import enum
import json
from dataclasses import dataclass, field
from typing import Any


class ToolKind(str, enum.Enum):
    """MCP-style tool annotation (readOnlyHint / destructiveHint)."""

    READ_ONLY = "READ_ONLY"
    MUTATING = "MUTATING"


class TerminationReason(str, enum.Enum):
    COMPLETED = "COMPLETED"                  # model produced a final answer
    ABORTED_ON_ERROR = "ABORTED_ON_ERROR"    # B0 stops at first tool error
    FAIL_FAST = "FAIL_FAST"                  # policy chose a graceful stop (B3 / TVR-M3)
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"    # hit B_llm or B_tool
    SPEND_CAP = "SPEND_CAP"                  # global USD cap of the LLM client hit
    LLM_ERROR = "LLM_ERROR"                  # unrecoverable API error (not an experimental fault)


@dataclass
class ToolCall:
    """One tool call requested by the model (OpenAI tool_calls entry)."""

    id: str
    name: str
    arguments_raw: str
    arguments: dict[str, Any] | None = None
    parse_error: str | None = None

    @classmethod
    def from_openai(cls, tc: dict[str, Any]) -> "ToolCall":
        fn = tc.get("function", {})
        raw = fn.get("arguments") or "{}"
        try:
            args = json.loads(raw)
            if not isinstance(args, dict):
                return cls(tc["id"], fn.get("name", ""), raw, None, "arguments must be a JSON object")
            return cls(tc["id"], fn.get("name", ""), raw, args, None)
        except json.JSONDecodeError as e:
            return cls(tc["id"], fn.get("name", ""), raw, None, str(e))


@dataclass
class ExecResult:
    """Outcome of one physical tool execution attempt (one unit of B_tool)."""

    tool: str
    args: dict[str, Any] | None
    ok: bool
    data: Any = None
    error: Any = None              # faults.exceptions.ToolError | None
    injected_fault: str | None = None  # ground truth, never shown to the model
    origin: str = "model"          # model | direct_retry | verify | safe_retry
    attempt_no: int = 0


@dataclass
class LLMResponse:
    message: dict[str, Any]        # assistant message, OpenAI format (role/content/tool_calls)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    cached: bool = False
    finish_reason: str | None = None


@dataclass
class AgentOutcome:
    final_answer: str
    termination: TerminationReason
    detail: str = ""
    messages: list[dict[str, Any]] = field(default_factory=list)
