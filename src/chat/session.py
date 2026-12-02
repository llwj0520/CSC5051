"""Multi-turn chat sessions for the agent workbench (web UI "Agent 工作台").

A session = one persistent sandbox database + one conversation. Every user turn runs the same framework-free agent
loop as the experiments (same system prompt, tools, executor, fault injector and recovery policies), with a fresh
per-turn budget and an optional one-turn fault script, and writes a normal trace file under results/chat/<session>/.
If the user's text is exactly one of the benchmark prompts, the turn is also judged against that task.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from src.core.agent_loop import SYSTEM_PROMPT, AgentRunner
from src.core.budget import BudgetAccountant
from src.core.llm_client import LLM
from src.core.mock_llm import OracleMockLLM
from src.core.state import TaskExecutionState
from src.core.types import TerminationReason
from src.faults.exceptions import PERMANENT_FAULTS, FaultType
from src.faults.injector import FaultInjector
from src.faults.profiles import build_profile
from src.harness.judge import judge_run
from src.policies import PolicyContext, make_policy
from src.replay.logger import TraceLogger
from src.tools.enterprise_tools import build_registry
from src.tools.executor import ToolExecutor
from src.tools.sandbox import Sandbox

STOPPED_NOTE = {
    TerminationReason.ABORTED_ON_ERROR: "工具报错后策略直接放弃了本轮",
    TerminationReason.FAIL_FAST: "恢复策略主动止损",
    TerminationReason.BUDGET_EXHAUSTED: "本轮预算已用完",
    TerminationReason.SPEND_CAP: "已达到 API 花费上限",
    TerminationReason.LLM_ERROR: "模型 API 调用失败",
}


@dataclass
class ChatTurn:
    turn_id: str
    text: str
    policy: str
    mode: str
    faults: list[dict[str, Any]]
    started: float
    record: dict[str, Any] | None = None
    error: str | None = None


@dataclass
class ChatSession:
    session_id: str
    out_dir: Path
    title: str = "新对话"
    created: float = field(default_factory=time.time)
    sandbox: Sandbox = field(default_factory=Sandbox.create)
    messages: list[dict[str, Any]] = field(default_factory=lambda: [{"role": "system", "content": SYSTEM_PROMPT}])
    turns: list[ChatTurn] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self) -> None:
        self.initial = self.sandbox.snapshot()

    # ------------------------------------------------------------------------------------------------ views
    def summary(self) -> dict[str, Any]:
        return {"session_id": self.session_id, "title": self.title, "created": self.created,
                "n_turns": len(self.turns), "busy": self.lock.locked()}

    def db_view(self) -> dict[str, Any]:
        """Current business state plus everything this session changed since it started."""
        now = self.sandbox.snapshot()
        return {"tables": {t: now[t] for t in ("reimbursements", "resource_bookings", "notification_outbox",
                                                  "department_budgets", "employees")},
                "changed": Sandbox.diff(self.initial, now)}

    # ------------------------------------------------------------------------------------------------ one turn
    def run_turn(self, turn: ChatTurn, llm: LLM, budget: tuple[int, int], task: dict[str, Any] | None,
                 on_event: Callable[[dict[str, Any]], None], on_delta: Callable[[int, str], None]) -> dict[str, Any]:
        if not self.turns or self.title == "新对话":
            self.title = turn.text[:28] + ("…" if len(turn.text) > 28 else "")
        before = self.sandbox.snapshot()
        acct = BudgetAccountant(*budget)
        state = TaskExecutionState(turn.turn_id)
        spec: Any = ({"name": "custom", "label": "chat", "rules": turn.faults} if turn.faults else "none")
        profile = build_profile(spec)
        injector = FaultInjector(profile, 42, turn.turn_id)
        logger = TraceLogger(self.out_dir / f"{turn.turn_id}.jsonl", turn.turn_id, on_event=on_event)
        logger.log("run_start", task_id=task["task_id"] if task else "chat", tier=task["tier"] if task else 0,
                   policy=turn.policy, seed=42, fault_profile=profile.name if turn.faults else "none",
                   budget={"llm": budget[0], "tool": budget[1]}, prompt=turn.text, db_snapshot=before,
                   session_id=self.session_id, turn_no=len(self.turns))
        registry = build_registry()
        executor = ToolExecutor(registry, self.sandbox, acct, injector, logger, state)
        ctx = PolicyContext(turn.turn_id, registry, executor, acct, state, logger)
        agent = AgentRunner(llm, make_policy(turn.policy), ctx, acct, logger)

        t0 = time.perf_counter()
        outcome = agent.run(turn.text, history=self.messages, on_delta=on_delta)
        latency_ms = (time.perf_counter() - t0) * 1000
        after = self.sandbox.snapshot()
        self.messages = self._close_conversation(outcome.messages, outcome.termination, outcome.final_answer,
                                                 outcome.detail)

        faults = [h["fault"] for h in injector.history]
        record: dict[str, Any] = {
            "run_id": turn.turn_id, "experiment": f"chat/{self.session_id}", "task_id": task["task_id"] if task else "chat",
            "policy": turn.policy, "fault_profile": profile.name if turn.faults else "none",
            "termination": outcome.termination.value, "termination_detail": outcome.detail,
            "final_answer": outcome.final_answer, "llm_calls": acct.llm_used, "tool_calls": acct.tool_used,
            "total_tokens": acct.total_tokens, "cost_usd": acct.cost_usd, "latency_ms": round(latency_ms, 1),
            "faults_injected": faults, "recovery": dict(state.recovery), "judged": task is not None,
            "had_permanent_fault": any(FaultType(f) in PERMANENT_FAULTS for f in faults),
        }
        if task is not None:
            record.update(judge_run(task, before, after, outcome.final_answer, outcome.termination).to_dict())
        logger.log("run_end", record=record, db_diff=Sandbox.diff(before, after))
        logger.close()
        turn.record = record
        return record

    @staticmethod
    def _close_conversation(messages: list[dict[str, Any]], term: TerminationReason, answer: str,
                            detail: str) -> list[dict[str, Any]]:
        """Keep the history valid for the next turn: every tool call gets a tool reply, and the turn ends with an
        assistant message even when the policy (not the model) ended it."""
        msgs = [dict(m) for m in messages]
        answered = {m.get("tool_call_id") for m in msgs if m.get("role") == "tool"}
        for m in list(msgs):
            for tc in m.get("tool_calls") or []:
                if tc["id"] not in answered:
                    msgs.append({"role": "tool", "tool_call_id": tc["id"],
                                 "content": json.dumps({"ok": False, "error": "未执行：本轮已终止"}, ensure_ascii=False)})
                    answered.add(tc["id"])
        if term != TerminationReason.COMPLETED:
            note = STOPPED_NOTE.get(term, term.value)
            text = answer or f"（{note}{'：' + detail if detail else ''}）"
            msgs.append({"role": "assistant", "content": text})
        return msgs


class ChatStore:
    """In-memory sessions (traces stay on disk under results/chat/)."""

    def __init__(self, root: Path, benchmark: list[dict[str, Any]]):
        self.root = root
        self.sessions: dict[str, ChatSession] = {}
        self.by_prompt = {t["prompt"].strip(): t for t in benchmark}

    def create(self) -> ChatSession:
        sid = time.strftime("%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
        s = ChatSession(sid, self.root / sid)
        self.sessions[sid] = s
        return s

    def get(self, sid: str) -> ChatSession | None:
        return self.sessions.get(sid)

    def match_task(self, text: str) -> dict[str, Any] | None:
        return self.by_prompt.get(text.strip())

    def mock_llm_for(self, text: str) -> LLM:
        task = self.match_task(text)
        if task is None:
            raise ValueError("Mock 模型只会按基准题的参考步骤执行，只能运行左侧的示例场景；自由提问请切换到真实模型。")
        return OracleMockLLM(task)
