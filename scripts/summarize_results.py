"""Recompute every table from raw runs.jsonl (no API calls): metrics CSV, paired test, fault matrix, taxonomy.

    python scripts/summarize_results.py results/exp2_main [--baseline B3 --method TVR]

Cross-experiment figures, LaTeX tables and the project-level taxonomy: scripts/generate_paper_assets.py.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.harness.metrics import fault_type_matrix, group_metrics, load_records, paired_bootstrap, write_csv  # noqa: E402
from src.harness.taxonomy import build_taxonomy, to_markdown  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("exp_dir", type=Path)
    ap.add_argument("--baseline", default="B3")
    ap.add_argument("--method", default="TVR")
    a = ap.parse_args()

    rows = load_records(a.exp_dir / "runs.jsonl")
    write_csv(group_metrics(rows, ["policy"]), a.exp_dir / "summary_by_policy.csv")
    write_csv(group_metrics(rows, ["policy", "tier"], with_ci=False), a.exp_dir / "summary_by_tier.csv")
    write_csv(fault_type_matrix(rows), a.exp_dir / "fault_matrix.csv")
    tests = {m: paired_bootstrap(rows, a.method, a.baseline, metric=m) for m in ("success", "side_effect")}
    (a.exp_dir / "paired_test.json").write_text(json.dumps(tests, indent=2))
    (a.exp_dir / "Failure_Taxonomy.md").write_text("# Failure taxonomy\n\n" + to_markdown(build_taxonomy(rows)) + "\n")
    print(json.dumps(tests, indent=2))
    print(f"tables written to {a.exp_dir}")


if __name__ == "__main__":
    main()
