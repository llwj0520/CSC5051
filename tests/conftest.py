import json
from pathlib import Path

import pytest

from src.core.budget import BudgetAccountant
from src.core.state import TaskExecutionState
from src.faults.injector import FaultInjector, FaultProfile
from src.policies import PolicyContext
from src.replay.logger import NullLogger
from src.tools.enterprise_tools import build_registry
from src.tools.executor import ToolExecutor
from src.tools.sandbox import Sandbox

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def tasks():
    path = ROOT / "benchmarks" / "ent_recover_bench_60.jsonl"
    if not path.exists():
        from src.harness.builder import build
        build(path)
    return {t["task_id"]: t for t in map(json.loads, path.read_text().splitlines())}


def make_env(profile=None, seed=42, task_id="T", budget=(8, 10)):
    sb = Sandbox.create()
    acct = BudgetAccountant(*budget)
    state = TaskExecutionState(task_id)
    reg = build_registry()
    inj = FaultInjector(profile or FaultProfile("none"), seed, task_id)
    ex = ToolExecutor(reg, sb, acct, inj, NullLogger(), state)
    ctx = PolicyContext(task_id, reg, ex, acct, state, NullLogger())
    return sb, acct, ex, ctx
