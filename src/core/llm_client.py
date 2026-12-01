"""OpenAI-compatible chat-completions client with a disk cache and a hard USD spend cap.

Real network hiccups (provider 429/5xx) are retried inside the OpenAI SDK (`max_retries`) and are NOT counted in
experiment metrics; experimental faults only ever come from the tool-layer FaultInjector.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from src.core.types import LLMResponse

ROOT = Path(__file__).resolve().parents[2]


class LLM(Protocol):
    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse: ...


class SpendCapExceeded(Exception):
    pass


class SpendLedger:
    """Process-wide USD ledger shared by all runs/threads (LM_BUDGET_USD)."""

    def __init__(self, cap_usd: float | None):
        self.cap_usd = cap_usd
        self.spent_usd = 0.0
        self._lock = threading.Lock()

    def check(self) -> None:
        if self.cap_usd is not None and self.spent_usd >= self.cap_usd:
            raise SpendCapExceeded(f"spent {self.spent_usd:.4f} USD >= cap {self.cap_usd} USD")

    def add(self, usd: float) -> None:
        with self._lock:
            self.spent_usd += usd


@dataclass
class LLMSettings:
    base_url: str
    api_key: str
    model: str
    temperature: float = 0.0
    price_in_per_m: float = 0.0
    price_out_per_m: float = 0.0
    spend_cap_usd: float | None = None
    extra_body: dict[str, Any] | None = None
    cache_dir: Path | None = field(default_factory=lambda: ROOT / ".lm_cache" / "chat_v1")
    timeout_s: float = 60.0
    max_retries: int = 3

    @classmethod
    def from_env(cls, **overrides: Any) -> "LLMSettings":
        try:
            from dotenv import load_dotenv
            load_dotenv(ROOT / ".env")
        except ImportError:
            pass
        extra = os.getenv("LM_EXTRA_BODY", "").strip()
        cap = os.getenv("LM_BUDGET_USD", "").strip()
        s = cls(
            base_url=os.getenv("LM_BASE_URL", "").strip() or "https://api.openai.com/v1",
            api_key=os.getenv("LM_API_KEY", "").strip(),
            model=os.getenv("LM_MODEL", "").strip() or "deepseek-v4.1-flash-1017",
            price_in_per_m=float(os.getenv("LM_PRICE_IN_PER_M", "0") or 0),
            price_out_per_m=float(os.getenv("LM_PRICE_OUT_PER_M", "0") or 0),
            spend_cap_usd=float(cap) if cap else None,
            extra_body=json.loads(extra) if extra else None,
        )
        for k, v in overrides.items():
            setattr(s, k, v)
        return s


class OpenAICompatibleLLM:
    def __init__(self, settings: LLMSettings, ledger: SpendLedger | None = None):
        if not settings.api_key:
            raise RuntimeError("LM_API_KEY is empty: fill in .env (see .env.example) or use llm_mode=oracle_mock")
        from openai import OpenAI  # imported lazily so mock-only runs do not need the SDK

        self.s = settings
        self.ledger = ledger or SpendLedger(settings.spend_cap_usd)
        self.client = OpenAI(api_key=settings.api_key, base_url=settings.base_url,
                             timeout=settings.timeout_s, max_retries=settings.max_retries)
        if settings.cache_dir:
            settings.cache_dir.mkdir(parents=True, exist_ok=True)

    def _key(self, messages: list[dict], tools: list[dict]) -> str:
        blob = json.dumps({"model": self.s.model, "temperature": self.s.temperature, "extra": self.s.extra_body,
                           "messages": messages, "tools": tools}, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha256(blob.encode()).hexdigest()

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        key = self._key(messages, tools)
        path = self.s.cache_dir / f"{key}.json" if self.s.cache_dir else None
        if path and path.exists():
            c = json.loads(path.read_text())
            return LLMResponse(message=c["message"], prompt_tokens=c["prompt_tokens"],
                               completion_tokens=c["completion_tokens"], cost_usd=c["cost_usd"],
                               latency_ms=c.get("latency_ms", 0.0), cached=True, finish_reason=c.get("finish_reason"))

        self.ledger.check()
        t0 = time.perf_counter()
        kwargs: dict[str, Any] = dict(model=self.s.model, messages=messages, temperature=self.s.temperature)
        if tools:
            kwargs.update(tools=tools, tool_choice="auto")
        if self.s.extra_body:
            kwargs["extra_body"] = self.s.extra_body
        resp = self.client.chat.completions.create(**kwargs)
        latency = (time.perf_counter() - t0) * 1000

        choice = resp.choices[0]
        m = choice.message
        message: dict[str, Any] = {"role": "assistant", "content": m.content}
        if m.tool_calls:
            message["tool_calls"] = [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in m.tool_calls
            ]
        pt = resp.usage.prompt_tokens if resp.usage else 0
        ct = resp.usage.completion_tokens if resp.usage else 0
        cost = pt / 1e6 * self.s.price_in_per_m + ct / 1e6 * self.s.price_out_per_m
        self.ledger.add(cost)

        out = LLMResponse(message=message, prompt_tokens=pt, completion_tokens=ct, cost_usd=cost,
                          latency_ms=latency, cached=False, finish_reason=choice.finish_reason)
        if path:
            path.write_text(json.dumps({"message": message, "prompt_tokens": pt, "completion_tokens": ct,
                                        "cost_usd": cost, "latency_ms": latency,
                                        "finish_reason": choice.finish_reason, "model": self.s.model},
                                       ensure_ascii=False))
        return out
