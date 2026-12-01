"""Run one experiment config.

    python scripts/run_experiment.py configs/experiments/exp2_main.yaml
    python scripts/run_experiment.py configs/experiments/exp6_side_effects.yaml --mock --limit 5
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.harness.metrics import group_metrics, write_csv  # noqa: E402
from src.harness.runner import ExperimentConfig, ExperimentRunner  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config")
    ap.add_argument("--mock", action="store_true", help="use OracleMockLLM (offline, 0 cost)")
    ap.add_argument("--limit", type=int, help="only the first N tasks")
    ap.add_argument("--name", help="override experiment name (results sub-directory)")
    ap.add_argument("--concurrency", type=int)
    a = ap.parse_args()

    cfg = ExperimentConfig.from_yaml(a.config, limit=a.limit, max_concurrency=a.concurrency,
                                     llm_mode="oracle_mock" if a.mock else None,
                                     name=(a.name or None))
    if a.mock and not a.name:
        cfg.name += "_mock"
    ExperimentRunner(cfg).run()

    from src.harness.metrics import load_records
    rows = load_records(cfg.out_dir / "runs.jsonl")
    keys = ["policy"] + (["fault_profile"] if len(cfg.fault_profiles) > 1 else []) + \
           (["budget_llm", "budget_tool"] if len(cfg.budgets) > 1 else [])
    table = group_metrics(rows, keys)
    write_csv(table, cfg.out_dir / "summary.csv")
    cols = keys + ["n_runs", "TSR", "RR", "DAR", "USER", "BER", "avg_llm_calls", "avg_tool_calls", "CPS_tokens"]
    print("\t".join(cols))
    for r in table:
        print("\t".join(f"{r[c]:.3f}" if isinstance(r[c], float) else str(r[c]) for c in cols))
    print(f"\nsummary -> {cfg.out_dir / 'summary.csv'}")


if __name__ == "__main__":
    main()
