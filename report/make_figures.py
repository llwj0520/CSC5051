"""Build the figures used by report/main.tex into report/figures/.

    .venv/bin/python report/make_figures.py      # result plots, re-drawn at the NeurIPS text width (5.5 in)
    bash scripts/render_figure.sh                 # method diagram (assets/tvr_method.pdf), copied here too

The plots come from scripts/generate_paper_assets.py (same data, same style). The canvas is narrowed from 7.0 in
to 6.3 in and two long panel titles are shortened, so that the text is about 7 pt once the figure is set at the
5.5 in text width.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "report" / "figures"
TARGET_WIDTH = 6.3
SHORT_TITLES = {
    "(a) Success rate, % (95% CI)": "(a) Success, % (95% CI)",
    "(b) Tokens per successful task": "(b) Tokens per success",
}
KEEP = {
    "fig1_main_exp2": "main_exp2",
    "fig3_side_effects_exp6": "side_effects_exp6",
    "fig4_intensity_exp4": "intensity_exp4",
    "fig5_ablation_exp5": "ablation_exp5",
    "fig6_budget_pareto_exp7": "budget_exp7",
}


def main() -> None:
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "scripts"))
    import generate_paper_assets as g  # noqa: E402

    from matplotlib.axes import Axes

    orig_subplots, orig_title = plt.subplots, Axes.set_title

    def narrow(*args, figsize=None, **kw):
        if figsize is not None and figsize[0] > TARGET_WIDTH:
            s = TARGET_WIDTH / figsize[0]
            figsize = (TARGET_WIDTH, figsize[1] * (1 + s) / 2)  # keep a little more height than a pure rescale
        return orig_subplots(*args, figsize=figsize, **kw)

    def short_title(self, label, *args, **kw):
        return orig_title(self, SHORT_TITLES.get(label, label), *args, **kw)

    plt.subplots, Axes.set_title = narrow, short_title
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        sys.argv = ["generate_paper_assets", "--out", tmp]
        g.main()
        for src, dst in KEEP.items():
            shutil.copy(Path(tmp) / f"{src}.pdf", OUT / f"{dst}.pdf")
    method = ROOT / "assets" / "tvr_method.pdf"
    if method.exists():
        shutil.copy(method, OUT / "tvr_method.pdf")
    print(f"figures in {OUT.relative_to(ROOT)}: {sorted(p.name for p in OUT.glob('*.pdf'))}")


if __name__ == "__main__":
    main()
