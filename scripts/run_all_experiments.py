"""Run exp1..exp7 in order (each resumes from its own checkpoint).

    python scripts/run_all_experiments.py            # real API (needs .env)
    python scripts/run_all_experiments.py --mock     # offline pipeline check
    python scripts/run_all_experiments.py --only exp1_clean exp6_side_effects
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.harness.runner import ExperimentConfig, ExperimentRunner  # noqa: E402

ORDER = ["exp1_clean", "exp2_main", "exp3_fault_matrix", "exp5_ablation", "exp6_side_effects",
         "exp4_intensity", "exp7_budget"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    for name in a.only or ORDER:
        cfg = ExperimentConfig.from_yaml(ROOT / "configs" / "experiments" / f"{name}.yaml",
                                         llm_mode="oracle_mock" if a.mock else None)
        if a.mock:
            cfg.name += "_mock"
        ExperimentRunner(cfg).run()


if __name__ == "__main__":
    main()
