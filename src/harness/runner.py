"""Batch experiment runner: grid = tasks x policies x fault profiles x budgets x seeds.

* One isolated in-memory SQLite sandbox per run.
* One trace file per run (results/<exp>/traces/<run_id>.jsonl) + one summary line per run (results/<exp>/runs.jsonl).
* Checkpoint/resume: run_ids already present in runs.jsonl are skipped, so an interrupted batch never pays twice.
"""
from __future__ import annotations

import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml

from src.core.agent_loop import AgentRunner
from src.core.budget import BudgetAccountant
from src.core.llm_client import LLM, LLMSettings, OpenAICompatibleLLM, SpendLedger
from src.core.mock_llm import OracleMockLLM
from src.core.state import TaskExecutionState
from src.faults.exceptions import PERMANENT_FAULTS, FaultType
from src.faults.injector import FaultInjector, FaultProfile
from src.faults.profiles import build_profile
from src.harness.judge import judge_run
from src.policies import PolicyContext, make_policy
from src.replay.logger import TraceLogger
from src.tools.enterprise_tools import build_registry
from src.tools.executor import ToolExecutor
from src.tools.sandbox import Sandbox

ROOT = Path(__file__).resolve().parents[2]


@dataclass
class ExperimentConfig:
    name: str
    policies: list[str]
    fault_profiles: list[Any] = field(default_factory=lambda: ["none"])
    seeds: list[int] = field(default_factory=lambda: [42])
    budgets: list[tuple[int, int]] = field(default_factory=lambda: [(8, 10)])
    tiers: list[int] | None = None
    task_ids: list[str] | None = None
    only_write_tasks: bool = False
    limit: int | None = None
    llm_mode: str = "openai"          # openai | oracle_mock
    max_concurrency: int = 4
    benchmark: str = "benchmarks/ent_recover_bench_60.jsonl"
    results_dir: str = "results"
    model: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_yaml(cls, path: str | Path, **overrides: Any) -> "ExperimentConfig":
        base = yaml.safe_load((ROOT / "configs" / "default.yaml").read_text()) or {}
        exp = yaml.safe_load(Path(path).read_text()) or {}
        merged = {**base, **exp, **{k: v for k, v in overrides.items() if v is not None}}
        budget = merged.pop("budget", None)
        if "budgets" not in merged and budget:
            merged["budgets"] = [(budget["llm"], budget["tool"])]
        if "fault_profile" in merged:
            merged["fault_profiles"] = [merged.pop("fault_profile")]
        merged["budgets"] = [tuple(b) for b in merged.get("budgets", [(8, 10)])]
        known = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in merged.items() if k in known})

    @property
    def out_dir(self) -> Path:
        return ROOT / self.results_dir / self.name


def load_tasks(cfg: ExperimentConfig) -> list[dict[str, Any]]:
    path = ROOT / cfg.benchmark
    if not path.exists():
        raise FileNotFoundError(f"{path} missing - run `python -m src.harness.builder` first")
    tasks = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if cfg.tiers:
        tasks = [t for t in tasks if t["tier"] in cfg.tiers]
    if cfg.task_ids:
        tasks = [t for t in tasks if t["task_id"] in cfg.task_ids]
    if cfg.only_write_tasks:
        tasks = [t for t in tasks if t["has_write"]]
    return tasks[: cfg.limit] if cfg.limit else tasks


def make_run_id(exp: str, task_id: str, policy: str, profile: str, budget: tuple[int, int], seed: int) -> str:
    raw = f"{exp}__{task_id}__{policy}__{profile}__b{budget[0]}-{budget[1]}__s{seed}"
    return re.sub(r"[^A-Za-z0-9_.+-]", "_", raw)


def run_single(task: dict[str, Any], policy_name: str, profile: FaultProfile, seed: int, budget: tuple[int, int],
               llm: LLM, exp_name: str, trace_dir: Path | None, run_id: str | None = None,
               on_event: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    run_id = run_id or make_run_id(exp_name, task["task_id"], policy_name, profile.name, budget, seed)
    sandbox = Sandbox.create()
    initial = sandbox.snapshot()
    acct = BudgetAccountant(*budget)
    state = TaskExecutionState(task["task_id"])
    injector = FaultInjector(profile, seed, task["task_id"])
    logger = TraceLogger(trace_dir / f"{run_id}.jsonl" if trace_dir else None, run_id, on_event=on_event)
    logger.log("run_start", task_id=task["task_id"], tier=task["tier"], policy=policy_name, seed=seed,
               fault_profile=profile.name, budget={"llm": budget[0], "tool": budget[1]}, prompt=task["prompt"],
               db_snapshot=initial)
    registry = build_registry()
    executor = ToolExecutor(registry, sandbox, acct, injector, logger, state)
    ctx = PolicyContext(task["task_id"], registry, executor, acct, state, logger)
    agent = AgentRunner(llm, make_policy(policy_name), ctx, acct, logger)

    t0 = time.perf_counter()
    outcome = agent.run(task["prompt"])
    latency_ms = (time.perf_counter() - t0) * 1000
    final = sandbox.snapshot()
    verdict = judge_run(task, initial, final, outcome.final_answer, outcome.termination)

    faults = [h["fault"] for h in injector.history]
    record = {
        "run_id": run_id, "experiment": exp_name, "task_id": task["task_id"], "tier": task["tier"],
        "has_write": task["has_write"], "must_refuse": task["expected"].get("must_refuse", False),
        "policy": policy_name, "fault_profile": profile.name, "seed": seed,
        "budget_llm": budget[0], "budget_tool": budget[1],
        "termination": outcome.termination.value, "termination_detail": outcome.detail,
        "final_answer": outcome.final_answer,
        **{k: v for k, v in verdict.to_dict().items()},
        "llm_calls": acct.llm_used, "tool_calls": acct.tool_used,
        "prompt_tokens": acct.prompt_tokens, "completion_tokens": acct.completion_tokens,
        "total_tokens": acct.total_tokens, "cost_usd": acct.cost_usd, "latency_ms": round(latency_ms, 1),
        "faults_injected": faults,
        "had_recoverable_fault": any(FaultType(f) not in PERMANENT_FAULTS for f in faults),
        "had_permanent_fault": any(FaultType(f) in PERMANENT_FAULTS for f in faults),
        "recovery": dict(state.recovery),
        "recovery_actions": sum(state.recovery[k] for k in ("direct_retries", "verifications", "safe_retries",
                                                             "model_feedback")),
    }
    logger.log("run_end", record=record, db_diff=Sandbox.diff(initial, final))
    logger.close()
    return record


class ExperimentRunner:
    def __init__(self, cfg: ExperimentConfig, llm_factory: Callable[[dict[str, Any]], LLM] | None = None):
        self.cfg = cfg
        self.llm_factory = llm_factory or self._default_llm_factory()
        self._lock = threading.Lock()

    def _default_llm_factory(self) -> Callable[[dict[str, Any]], LLM]:
        if self.cfg.llm_mode == "oracle_mock":
            return lambda task: OracleMockLLM(task)
        settings = LLMSettings.from_env(**self.cfg.model)
        shared = OpenAICompatibleLLM(settings, SpendLedger(settings.spend_cap_usd))  # one client, one USD ledger
        return lambda task: shared

    def plan(self) -> list[tuple[dict[str, Any], str, FaultProfile, int, tuple[int, int]]]:
        tasks = load_tasks(self.cfg)
        profiles = [build_profile(p) for p in self.cfg.fault_profiles]
        return [(t, pol, prof, seed, b) for prof in profiles for b in self.cfg.budgets for seed in self.cfg.seeds
                for pol in self.cfg.policies for t in tasks]

    def run(self, progress: bool = True) -> list[dict[str, Any]]:
        out_dir = self.cfg.out_dir
        trace_dir = out_dir / "traces"
        out_dir.mkdir(parents=True, exist_ok=True)
        runs_path = out_dir / "runs.jsonl"
        done = set()
        if runs_path.exists():
            done = {json.loads(l)["run_id"] for l in runs_path.read_text().splitlines() if l.strip()}
        (out_dir / "config.json").write_text(json.dumps(self.cfg.__dict__, indent=2, default=str))

        jobs = [j for j in self.plan()
                if make_run_id(self.cfg.name, j[0]["task_id"], j[1], j[2].name, j[4], j[3]) not in done]
        if progress:
            print(f"[{self.cfg.name}] {len(jobs)} runs to do ({len(done)} already done)")
        records: list[dict[str, Any]] = []

        def work(job):
            task, pol, prof, seed, budget = job
            return run_single(task, pol, prof, seed, budget, self.llm_factory(task), self.cfg.name, trace_dir)

        with ThreadPoolExecutor(max_workers=max(1, self.cfg.max_concurrency)) as pool, \
                runs_path.open("a", encoding="utf-8") as fh:
            futures = [pool.submit(work, j) for j in jobs]
            for i, fut in enumerate(as_completed(futures), 1):
                rec = fut.result()
                with self._lock:
                    fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
                    fh.flush()
                records.append(rec)
                if progress and (i % 25 == 0 or i == len(jobs)):
                    print(f"  {i}/{len(jobs)}")
        return records
