"""FastAPI backend for the SafeOps-Agent web app (PROJECT_PLAN Phase 6).

    .venv/bin/uvicorn src.api.server:app --port 8000        # API (+ the built frontend from web/dist, if present)

* Read-only views over results/ (experiments, run records, traces, summaries).
* Playground: runs one benchmark task with a chosen policy / fault script / budget, streams every trace event (SSE).
* Chat workbench: multi-turn conversations with the agent over a persistent sandbox, streamed token by token.
Playground runs are saved under results/playground*/, chat turns under results/chat/<session>/.
"""
from __future__ import annotations

import asyncio
import csv
import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.chat.session import ChatStore, ChatTurn
from src.core.llm_client import LLMSettings, OpenAICompatibleLLM, SpendLedger
from src.core.mock_llm import OracleMockLLM
from src.faults.exceptions import FaultType
from src.faults.injector import MUTATING_ONLY, READ_ONLY_ONLY
from src.faults.profiles import build_profile
from src.harness.runner import ROOT, run_single
from src.policies import POLICY_NAMES
from src.tools.enterprise_tools import build_registry

RESULTS = ROOT / "results"
BENCHMARK = ROOT / "benchmarks" / "ent_recover_bench_60.jsonl"
WEB_DIST = ROOT / "web" / "dist"
PLAYGROUND = "playground"
_SAFE = re.compile(r"^[A-Za-z0-9_.+-]+$")

app = FastAPI(title="SafeOps-Agent API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


# ---------------------------------------------------------------------------------------------- helpers
def _safe(name: str) -> str:
    if not _SAFE.match(name):
        raise HTTPException(400, f"bad name: {name!r}")
    return name


def _exp_dir(name: str) -> Path:
    d = RESULTS / _safe(name)
    if not (d / "runs.jsonl").exists() and not (d / "traces").exists():
        raise HTTPException(404, f"experiment {name!r} not found")
    return d


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def _tasks() -> dict[str, dict[str, Any]]:
    return {t["task_id"]: t for t in _read_jsonl(BENCHMARK)}


# ---------------------------------------------------------------------------------------------- read-only API
@app.get("/api/meta")
def meta() -> dict[str, Any]:
    reg = build_registry()
    tools = [{"name": n, "kind": reg.kind_of(n).value} for n in reg.names()]
    faults = [{"name": f.value,
               "applies_to": "MUTATING" if f in MUTATING_ONLY else "READ_ONLY" if f in READ_ONLY_ONLY else "*"}
              for f in FaultType]
    try:
        st = LLMSettings.from_env()
        model = {"name": st.model, "host": st.base_url.split("//")[-1].split("/")[0], "has_key": bool(st.api_key)}
    except Exception:  # noqa: BLE001
        model = {"name": "?", "host": "?", "has_key": False}
    return {"policies": POLICY_NAMES, "faults": faults, "tools": tools, "budget": {"llm": 8, "tool": 10}, "model": model}


@app.get("/api/tasks")
def tasks() -> list[dict[str, Any]]:
    return [{"task_id": t["task_id"], "tier": t["tier"], "prompt": t["prompt"], "has_write": t["has_write"],
             "must_refuse": t["expected"].get("must_refuse", False)} for t in _tasks().values()]


@app.get("/api/experiments")
def experiments() -> list[dict[str, Any]]:
    out = []
    for d in sorted(RESULTS.iterdir()) if RESULTS.exists() else []:
        runs = d / "runs.jsonl"
        if not d.is_dir() or not runs.exists():
            continue
        n = sum(1 for l in runs.read_text(encoding="utf-8").splitlines() if l.strip())
        out.append({"name": d.name, "n_runs": n, "mock": d.name.endswith("_mock"),
                    "has_summary": (d / "summary.csv").exists(), "mtime": runs.stat().st_mtime})
    return out


@app.get("/api/experiments/{name}/runs")
def runs(name: str) -> list[dict[str, Any]]:
    return _read_jsonl(_exp_dir(name) / "runs.jsonl")


@app.get("/api/experiments/{name}/summary")
def summary(name: str) -> list[dict[str, Any]]:
    path = _exp_dir(name) / "summary.csv"
    if not path.exists():
        raise HTTPException(404, "no summary.csv - run scripts/summarize_results.py")
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


@app.get("/api/experiments/{name}/traces/{run_id}")
def trace(name: str, run_id: str) -> list[dict[str, Any]]:
    path = _exp_dir(name) / "traces" / f"{_safe(run_id)}.jsonl"
    if not path.exists():
        raise HTTPException(404, f"trace {run_id!r} not found")
    return _read_jsonl(path)


# ---------------------------------------------------------------------------------------------- live playground
class FaultSpec(BaseModel):
    fault: FaultType
    target: str = "*"                      # tool name | MUTATING | READ_ONLY | *
    nth: int = Field(1, ge=1, le=20)       # fire on the n-th matching logical call
    k: int = Field(1, ge=1, le=5)          # consecutive failing attempts


class PlaygroundRequest(BaseModel):
    task_id: str
    policy: str
    faults: list[FaultSpec] = []
    budget_llm: int = Field(8, ge=1, le=30)
    budget_tool: int = Field(10, ge=1, le=40)
    seed: int = 42
    mode: Literal["openai", "mock"] = "mock"


class _LiveRun:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.done = False
        self.error: str | None = None
        self.lock = threading.Lock()

    def push(self, ev: dict[str, Any]) -> None:
        with self.lock:
            self.events.append(ev)


_live: dict[str, _LiveRun] = {}
_llm_lock = threading.Lock()
_shared_llm: OpenAICompatibleLLM | None = None
_slots = threading.BoundedSemaphore(2)   # at most two live runs at once


def _real_llm() -> OpenAICompatibleLLM:
    global _shared_llm
    with _llm_lock:
        if _shared_llm is None:
            settings = LLMSettings.from_env()
            _shared_llm = OpenAICompatibleLLM(settings, SpendLedger(settings.spend_cap_usd))
        return _shared_llm


@app.post("/api/playground")
def start_playground(req: PlaygroundRequest) -> dict[str, Any]:
    all_tasks = _tasks()
    if req.task_id not in all_tasks:
        raise HTTPException(400, f"unknown task {req.task_id!r}")
    if req.policy not in POLICY_NAMES:
        raise HTTPException(400, f"unknown policy {req.policy!r}")
    task = all_tasks[req.task_id]
    if req.faults:
        label = "+".join(f"{f.fault.value}@{f.target}#{f.nth}x{f.k}" for f in req.faults)
        spec: Any = {"name": "custom", "label": label,
                     "rules": [{"fault": f.fault.value, "target": f.target, "nth": f.nth, "k": f.k}
                               for f in req.faults]}
    else:
        spec = "none"
    profile = build_profile(spec)
    try:
        llm = OracleMockLLM(task) if req.mode == "mock" else _real_llm()
    except Exception as e:  # noqa: BLE001 - e.g. missing .env
        raise HTTPException(500, f"cannot create LLM client: {e}") from e
    if not _slots.acquire(blocking=False):
        raise HTTPException(429, "two playground runs are already in progress")

    exp = f"{PLAYGROUND}_mock" if req.mode == "mock" else PLAYGROUND
    run_id = f"{exp}__{req.task_id}__{req.policy}__{time.strftime('%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
    live = _LiveRun()
    _live[run_id] = live
    out_dir = RESULTS / exp

    def work() -> None:
        try:
            rec = run_single(task, req.policy, profile, req.seed, (req.budget_llm, req.budget_tool), llm, exp,
                             out_dir / "traces", run_id=run_id, on_event=live.push)
            with (out_dir / "runs.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        except Exception as e:  # noqa: BLE001
            live.error = f"{type(e).__name__}: {e}"
        finally:
            live.done = True
            _slots.release()

    threading.Thread(target=work, daemon=True).start()
    return {"run_id": run_id, "experiment": exp}


def _sse(live: _LiveRun) -> StreamingResponse:
    async def gen():
        i = 0
        while True:
            with live.lock:
                batch = live.events[i:]
            for ev in batch:
                yield f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
            i += len(batch)
            if live.done and i >= len(live.events):
                if live.error:
                    yield f"event: failed\ndata: {json.dumps({'error': live.error}, ensure_ascii=False)}\n\n"
                yield "event: done\ndata: {}\n\n"
                return
            await asyncio.sleep(0.08)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/playground/{run_id}/stream")
async def stream(run_id: str) -> StreamingResponse:
    live = _live.get(_safe(run_id))
    if live is None:
        raise HTTPException(404, "unknown or expired playground run")
    return _sse(live)


# ---------------------------------------------------------------------------------------------- chat workbench
_chat = ChatStore(RESULTS / "chat", list(_tasks().values()))


class ChatTurnRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)
    policy: str = "TVR"
    faults: list[FaultSpec] = []
    budget_llm: int = Field(8, ge=1, le=30)
    budget_tool: int = Field(10, ge=1, le=40)
    mode: Literal["openai", "mock"] = "openai"


def _session(sid: str):
    s = _chat.get(_safe(sid))
    if s is None:
        raise HTTPException(404, "会话不存在（服务重启后内存中的会话会清空，轨迹文件仍在 results/chat/）")
    return s


@app.get("/api/chat/sessions")
def chat_sessions() -> list[dict[str, Any]]:
    return [s.summary() for s in sorted(_chat.sessions.values(), key=lambda s: -s.created)]


@app.post("/api/chat/sessions")
def chat_new() -> dict[str, Any]:
    return _chat.create().summary()


@app.delete("/api/chat/sessions/{sid}")
def chat_delete(sid: str) -> dict[str, Any]:
    _session(sid)
    _chat.sessions.pop(sid, None)
    return {"ok": True}


@app.get("/api/chat/sessions/{sid}")
def chat_get(sid: str) -> dict[str, Any]:
    s = _session(sid)
    turns = []
    for t in s.turns:
        path = s.out_dir / f"{t.turn_id}.jsonl"
        turns.append({"turn_id": t.turn_id, "text": t.text, "policy": t.policy, "mode": t.mode, "faults": t.faults,
                      "record": t.record, "error": t.error, "events": _read_jsonl(path)})
    return {**s.summary(), "turns": turns}


@app.get("/api/chat/sessions/{sid}/db")
def chat_db(sid: str) -> dict[str, Any]:
    return _session(sid).db_view()


@app.post("/api/chat/sessions/{sid}/turns")
def chat_turn(sid: str, req: ChatTurnRequest) -> dict[str, Any]:
    s = _session(sid)
    if req.policy not in POLICY_NAMES:
        raise HTTPException(400, f"unknown policy {req.policy!r}")
    try:
        llm = _chat.mock_llm_for(req.text) if req.mode == "mock" else _real_llm()
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:  # noqa: BLE001 - e.g. missing key
        raise HTTPException(500, f"无法创建模型客户端: {e}") from e
    if not s.lock.acquire(blocking=False):
        raise HTTPException(409, "这个会话上一轮还没结束")

    turn = ChatTurn(f"turn-{len(s.turns) + 1:02d}-{uuid.uuid4().hex[:4]}", req.text, req.policy, req.mode,
                    [f.model_dump(mode="json") for f in req.faults], time.time())
    s.turns.append(turn)
    live = _LiveRun()
    _live[turn.turn_id] = live
    task = _chat.match_task(req.text)

    def work() -> None:
        try:
            s.run_turn(turn, llm, (req.budget_llm, req.budget_tool), task, on_event=live.push,
                       on_delta=lambda n, t: live.push({"type": "delta", "llm_no": n, "text": t}))
        except Exception as e:  # noqa: BLE001
            turn.error = live.error = f"{type(e).__name__}: {e}"
        finally:
            live.done = True
            s.lock.release()

    threading.Thread(target=work, daemon=True).start()
    return {"turn_id": turn.turn_id, "judged_task": task["task_id"] if task else None}


@app.get("/api/chat/turns/{turn_id}/stream")
async def chat_stream(turn_id: str) -> StreamingResponse:
    live = _live.get(_safe(turn_id))
    if live is None:
        raise HTTPException(404, "unknown turn")
    return _sse(live)


# ---------------------------------------------------------------------------------------------- built frontend
if WEB_DIST.exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str) -> FileResponse:
        f = WEB_DIST / path
        return FileResponse(f if path and f.is_file() and WEB_DIST in f.resolve().parents else WEB_DIST / "index.html")
