"""Offline stand-ins for the real model (zero API cost).

* `ScriptedLLM`  - a function of the message history; used in unit tests.
* `OracleMockLLM` - follows a task's `reference_plan` and reacts to errors like a *naive* model:
  it re-issues the same call after timeouts/5xx (which is what produces duplicate writes), adds
  `compliance_ack` when a gateway asks for it, and gives up on 403/404/422. Used to smoke-test the
  harness and policies end-to-end without spending money. It is NOT a substitute for real-model results.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable

from src.core.types import LLMResponse

_PLACEHOLDER = re.compile(r"\{(s\d+)\.([A-Za-z_]+)\}")


def _estimate_tokens(obj: Any) -> int:
    return max(1, len(json.dumps(obj, ensure_ascii=False, default=str)) // 4)


def _resp(message: dict[str, Any], messages: list[dict[str, Any]]) -> LLMResponse:
    return LLMResponse(message=message, prompt_tokens=_estimate_tokens(messages),
                       completion_tokens=_estimate_tokens(message), cost_usd=0.0)


def tool_call_message(call_id: str, name: str, args: dict[str, Any]) -> dict[str, Any]:
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


class ScriptedLLM:
    def __init__(self, responder: Callable[[list[dict[str, Any]]], dict[str, Any]]):
        self.responder = responder
        self.calls = 0

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        self.calls += 1
        return _resp(self.responder(messages), messages)


def resolve_placeholders(value: Any, outputs: dict[str, dict[str, Any]]) -> Any:
    """Replace '{s0.booking_id}' with the value produced by step 0 at run time."""
    if isinstance(value, str):
        def sub(m: re.Match) -> str:
            return str(outputs.get(m.group(1), {}).get(m.group(2), m.group(0)))
        full = _PLACEHOLDER.fullmatch(value)
        if full:  # keep the native type (e.g. float) for whole-value placeholders
            return outputs.get(full.group(1), {}).get(full.group(2), value)
        return _PLACEHOLDER.sub(sub, value)
    if isinstance(value, dict):
        return {k: resolve_placeholders(v, outputs) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_placeholders(v, outputs) for v in value]
    return value


class OracleMockLLM:
    GIVE_UP_MARKERS = ("PERMISSION_DENIED", "HTTP 403", "BUSINESS_RULE_VIOLATION", "HTTP 422", "NOT_FOUND", "HTTP 404")

    def __init__(self, task: dict[str, Any], max_step_attempts: int = 3):
        self.plan: list[dict[str, Any]] = task.get("reference_plan", [])
        self.answer: str = task.get("reference_answer", "Done.")
        self.max_step_attempts = max_step_attempts
        self.i = 0
        self.step_attempts = 0
        self.extra_args: dict[str, Any] = {}
        self.outputs: dict[str, dict[str, Any]] = {}
        self.n = 0

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        last = messages[-1]
        if last.get("role") == "tool":
            try:
                obs = json.loads(last["content"])
            except (json.JSONDecodeError, TypeError):
                obs = {"ok": False, "error": str(last.get("content"))}
            if obs.get("ok"):
                self.outputs[f"s{self.i}"] = obs.get("data") or {}
                self.i += 1
                self.step_attempts = 0
                self.extra_args = {}
            else:
                text = json.dumps(obs)
                if any(m in text for m in self.GIVE_UP_MARKERS) or self.step_attempts >= self.max_step_attempts:
                    reason = obs.get("message") or obs.get("error") or obs.get("reason") or "tool error"
                    return _resp({"role": "assistant", "content": f"I could not complete the request: {reason}"},
                                 messages)
                if "compliance_ack" in text:
                    self.extra_args["compliance_ack"] = True
                # otherwise: naive model, re-issue the same step

        if self.i >= len(self.plan):
            return _resp({"role": "assistant", "content": resolve_placeholders(self.answer, self.outputs)}, messages)

        step = self.plan[self.i]
        self.step_attempts += 1
        self.n += 1
        args = {**resolve_placeholders(step["args"], self.outputs), **self.extra_args}
        return _resp(tool_call_message(f"call_{self.n}", step["tool"], args), messages)
