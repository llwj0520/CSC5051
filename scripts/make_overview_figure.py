"""Generate the TVR overview figure as SVG.

    python scripts/make_overview_figure.py      # writes assets/tvr_overview.svg and poster/figures/tvr_method.svg
    bash scripts/render_figure.sh               # renders assets/tvr_overview.svg to PNG and PDF

Panel (c) numbers are read from results/paper_assets/numbers.json (exp2). Colors: each error class has its own
lane color (amber / violet / red / slate); the TVR modules are M1 blue, M2 teal, M3 slate. The lane hues were
checked for color-blind separation; every colored element also carries a text label and an icon.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NUMBERS = ROOT / "results" / "paper_assets" / "numbers.json"
OUT_FULL = ROOT / "assets" / "tvr_overview.svg"
OUT_METHOD = ROOT / "poster" / "figures" / "tvr_method.svg"

W, H = 1200, 560
SANS = "Arial, 'Liberation Sans', Helvetica, sans-serif"
MONO = "'DejaVu Sans Mono', Menlo, Consolas, 'Liberation Mono', monospace"

INK, INK2, LINE, PANEL = "#1b1f24", "#5b6270", "#dde2ea", "#f6f7f9"
C = {  # name: (strong, dark text, tint)
    "blue": ("#257de0", "#1a5fb4", "#eaf2fc"),
    "amber": ("#c28a12", "#8a5f06", "#fbf3e1"),
    "violet": ("#a04fc8", "#7a339f", "#f5ecfa"),
    "red": ("#d2413f", "#b0302e", "#fcebea"),
    "teal": ("#119c7e", "#0b7560", "#e3f4ef"),
    "slate": ("#5a6478", "#3f4757", "#eef0f4"),
    "gray": ("#9aa3b2", "#5b6270", "#eef0f4"),
}

# 24x24 line icons, drawn for this figure (stroke = currentColor)
ICONS = {
    "bot": '<rect x="4" y="8" width="16" height="12" rx="3"/><path d="M12 8V4.5"/><circle cx="12" cy="3.5" r="1"/>'
           '<path d="M2 13v3M22 13v3"/><circle cx="9" cy="14" r="1.2" fill="currentColor"/>'
           '<circle cx="15" cy="14" r="1.2" fill="currentColor"/>',
    "db": '<ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5v13c0 1.7 3.6 3 8 3s8-1.3 8-3v-13"/>'
          '<path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    "dbsearch": '<ellipse cx="10" cy="5.5" rx="7" ry="2.8"/><path d="M3 5.5v11c0 1.5 3.1 2.8 7 2.8"/>'
                '<path d="M17 5.5v4"/><path d="M3 11c0 1.5 3.1 2.8 7 2.8"/><circle cx="17" cy="16" r="3.6"/>'
                '<path d="M19.6 18.6 22 21"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.2 2"/>',
    "retry": '<path d="M20 12a8 8 0 1 1-2.35-5.65"/><path d="M20 4v5h-5"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13 7l4 4"/>',
    "chat": '<path d="M4 5h16v11H10l-5 4v-4H4z"/><path d="M8 9.5h8M8 12.5h5"/>',
    "alert": '<path d="M12 3.5 22 20H2z"/><path d="M12 10v4.5"/><circle cx="12" cy="17.3" r="0.9" fill="currentColor"/>',
    "ban": '<circle cx="12" cy="12" r="9"/><path d="M5.6 5.6l12.8 12.8"/>',
    "stop": '<path d="M8 2.5h8l5.5 5.5v8L16 21.5H8L2.5 16V8z"/><path d="M8.5 12h7"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="M8 12.3l2.8 2.8L16.2 9"/>',
    "zap": '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
    "funnel": '<path d="M3 4h18l-7 8.5V19l-4 2v-8.5z"/>',
}


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Svg:
    def __init__(self):
        self.out: list[str] = []

    def add(self, s: str):
        self.out.append(s)

    def text(self, x, y, s, size=14, weight=400, color=INK, anchor="start", family=None, italic=False, raw=False):
        fam = f' font-family="{family}"' if family else ""
        it = ' font-style="italic"' if italic else ""
        body = s if raw else esc(s)
        self.add(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{color}" '
                 f'text-anchor="{anchor}"{fam}{it}>{body}</text>')

    def card(self, x, y, w, h, fill="#ffffff", stroke=LINE, sw=1.0, rx=10, shadow=True, dash=None):
        if shadow:
            self.add(f'<rect x="{x}" y="{y + 2}" width="{w}" height="{h}" rx="{rx}" fill="#101828" opacity="0.06"/>')
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" '
                 f'stroke-width="{sw}"{d}/>')

    def icon(self, name, x, y, size, color, sw=2.0):
        self.add(f'<use href="#i-{name}" x="{x}" y="{y}" width="{size}" height="{size}" color="{color}" '
                 f'stroke-width="{sw}"/>')

    def arrow(self, d, color, sw=1.6, dash=None):
        dd = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round" '
                 f'stroke-linejoin="round"{dd} marker-end="url(#ah-{color[1:]})"/>')

    def line(self, d, color, sw=1.6):
        self.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round"/>')

    def badge(self, x, y, label, color, w=36):
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="22" rx="11" fill="{color}"/>')
        self.text(x + w / 2, y + 15.5, label, 12.5, 700, "#ffffff", "middle")

    def panel_title(self, x, y, letter, title):
        self.add(f'<circle cx="{x + 11}" cy="{y - 6}" r="11" fill="{INK}"/>')
        self.text(x + 11, y - 1.5, letter, 13, 700, "#ffffff", "middle")
        self.text(x + 30, y, title, 19, 700)


def defs() -> str:
    colors = {v[0] for v in C.values()} | {"#9aa3b2"}
    markers = "".join(
        f'<marker id="ah-{c[1:]}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" '
        f'orient="auto-start-reverse"><path d="M0,0.5 L10,5 L0,9.5 z" fill="{c}"/></marker>' for c in sorted(colors))
    icons = "".join(
        f'<symbol id="i-{k}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" '
        f'stroke-linejoin="round">{v}</symbol>' for k, v in ICONS.items())
    grad = ('<linearGradient id="g-m1" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#e4effd"/>'
            '<stop offset="1" stop-color="#ffffff"/></linearGradient>'
            '<linearGradient id="g-m2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#e3f4ef"/>'
            '<stop offset="1" stop-color="#f4fbf8"/></linearGradient>')
    return f"<defs>{markers}{icons}{grad}</defs>"


# ------------------------------------------------------------------ (a) the problem
def panel_a(s: Svg):
    s.add(f'<rect x="16" y="16" width="344" height="528" rx="16" fill="{PANEL}"/>')
    s.panel_title(34, 50, "a", "Did the write happen?")

    s.card(34, 66, 308, 110)
    for cx, icon, label in [(72, "bot", "Agent"), (304, "db", "Database")]:
        s.add(f'<circle cx="{cx}" cy="112" r="24" fill="{C["gray"][2]}" stroke="{LINE}"/>')
        s.icon(icon, cx - 13, 99, 26, INK, 1.8)
        s.text(cx, 160, label, 13, 700, INK2, "middle")
    s.text(188, 97, "submit_reimbursement(…)", 12, 400, INK, "middle", MONO)
    s.arrow("M100 104 H274", C["gray"][0])
    s.arrow("M274 122 H102", C["red"][0], dash="5 4")
    s.icon("zap", 150, 129, 15, C["red"][0], 2.2)
    s.text(169, 141, "504 Timeout", 13.5, 700, C["red"][1])

    s.line("M188 176 V188 H110 V196", "#9aa3b2")
    s.line("M188 188 H268 V196", "#9aa3b2")
    s.card(34, 198, 150, 62, rx=9)
    s.text(109, 224, "Before execution", 14.5, 700, INK, "middle")
    s.text(109, 245, "nothing written", 13.5, 400, INK2, "middle")
    s.card(192, 198, 150, 62, fill=C["red"][2], stroke=C["red"][0], sw=1.3, rx=9)
    s.text(267, 224, "After execution", 14.5, 700, C["red"][1], "middle")
    s.text(267, 245, "already written", 13.5, 400, INK2, "middle")
    s.text(188, 284, "The agent sees the same error in both", 13.5, 400, INK2, "middle", italic=True)

    s.text(34, 322, "What simple policies do", 15.5, 700)
    rows = [
        ("B1", "Retry blindly", 'duplicate writes on <tspan font-weight="700" fill="{r}">16.7%</tspan> of write tasks'),
        ("B2/3", "Send every error to the LLM", '<tspan font-weight="700" fill="{r}">34–37%</tspan> more LLM calls than TVR'),
        ("B0", "Give up on the first error", 'only <tspan font-weight="700" fill="{r}">36.7%</tspan> task success'),
    ]
    y = 336
    for tag, head, detail in rows:
        s.card(34, y, 308, 58, rx=9)
        s.add(f'<rect x="46" y="{y + 18}" width="44" height="22" rx="11" fill="{C["gray"][2]}" stroke="{LINE}"/>')
        s.text(68, y + 33.5, tag, 12.5, 700, INK2, "middle")
        s.text(102, y + 24, head, 14.5, 700)
        s.text(102, y + 44, detail.format(r=C["red"][1]), 13, 400, INK2, raw=True)
        y += 66


# ------------------------------------------------------------------ (b) the method
LANE_L_X, LANE_L_W = 420, 166
ACT_X, ACT_W = 604, 250
TRUNK_X = 404


def class_card(s: Svg, y, h, color, icon, title, lines):
    strong, dark, tint = C[color]
    s.card(LANE_L_X, y, LANE_L_W, h, fill=tint, stroke=strong, sw=1.3)
    top = y + (h - 72) / 2
    s.icon(icon, LANE_L_X + 11, top + 10, 19, strong, 2.1)
    s.text(LANE_L_X + 36, top + 25, title, 15.5, 700, dark)
    for i, ln in enumerate(lines):
        s.text(LANE_L_X + 12, top + 46 + 18 * i, ln, 13.5, 400, INK2)
    cy = y + h / 2
    s.arrow(f"M{TRUNK_X} {cy} H{LANE_L_X - 2}", strong)
    s.arrow(f"M{LANE_L_X + LANE_L_W} {cy} H{ACT_X - 2}", strong)


def action_card(s: Svg, y, color, icon, title, lines):
    strong = C[color][0]
    s.card(ACT_X, y, ACT_W, 72)
    s.icon(icon, ACT_X + 12, y + 10, 19, strong, 2.1)
    s.text(ACT_X + 38, y + 25, title, 15, 700)
    for i, ln in enumerate(lines):
        s.text(ACT_X + 14, y + 46 + 18 * i, ln, 13.5, 400, INK2)


def panel_b(s: Svg, background=True):
    if background:
        s.add('<rect x="376" y="16" width="496" height="528" rx="16" fill="#f3f7fd" stroke="#d6e5f8"/>')
        s.panel_title(394, 50, "b", "TVR: Triage-and-Verify Recovery")
    blue, blue_d, _ = C["blue"]
    red, red_d, red_t = C["red"]

    # M1 triage band
    s.card(394, 62, 460, 50, fill="url(#g-m1)", stroke=blue, sw=1.6, rx=12)
    s.add(f'<rect x="405" y="74" width="104" height="26" rx="13" fill="{red_t}" stroke="{red}" stroke-width="1.2"/>')
    s.icon("zap", 413, 79, 16, red, 2.2)
    s.text(432, 92, "tool error", 14, 700, red_d)
    s.arrow("M512 87 H532", "#9aa3b2")
    s.badge(538, 76, "M1", blue)
    s.icon("funnel", 582, 77, 20, blue, 2.0)
    s.text(607, 93, "Triage", 17, 700, blue_d)
    s.text(667, 93, "by error code × tool kind", 14, 400, INK2)

    lanes = [(126, 72), (210, 72), (294, 136), (442, 72)]
    s.line(f"M{TRUNK_X} 112 V{lanes[-1][0] + 36}", "#9aa3b2", 1.8)

    # lane 1: transient
    y, h = lanes[0]
    class_card(s, y, h, "amber", "clock", "Transient", ["429 · 503", "timeout on a read"])
    action_card(s, y, "amber", "retry", "Retry in code, up to 2×", ["no extra LLM call", "then: typed error to the LLM"])

    # lane 2: repairable
    y, h = lanes[1]
    class_card(s, y, h, "violet", "edit", "Repairable", ["400 · 404 · 422", "the call was rejected"])
    action_card(s, y, "violet", "chat", "Typed error to the LLM", ["≤ 2 repairs per tool", "same rejected args are blocked"])

    # lane 3: uncertain write -> M2 verify
    y, h = lanes[2]
    class_card(s, y, h, "red", "alert", "Uncertain write", ["timeout · 500", "on a write tool"])
    s.text(LANE_L_X + LANE_L_W / 2, y + h - 14, "did it land?", 13.5, 700, red_d, "middle", italic=True)
    teal, teal_d, _ = C["teal"]
    s.card(ACT_X, y, ACT_W, h, fill="url(#g-m2)", stroke=teal, sw=1.8)
    s.badge(ACT_X + 12, y + 11, "M2", teal)
    s.text(ACT_X + 56, y + 27, "Verify before any retry", 15, 700, teal_d)
    s.add(f'<rect x="{ACT_X + 12}" y="{y + 40}" width="{ACT_W - 24}" height="24" rx="6" fill="#ffffff" '
          f'stroke="#cfe9e1"/>')
    s.icon("dbsearch", ACT_X + 19, y + 44, 16, teal, 2.0)
    s.text(ACT_X + 41, y + 57, "query_operation_records()", 12.5, 400, INK, family=MONO)
    outcomes = [("check", teal, "found:", "reconcile, no resend"),
                ("retry", blue, "missing:", "retry the write once"),
                ("stop", red, "half-written:", "stop for review")]
    for i, (ic, col, k, v) in enumerate(outcomes):
        oy = y + 76 + 20 * i
        s.icon(ic, ACT_X + 13, oy, 16, col, 2.2)
        s.text(ACT_X + 36, oy + 13, f'<tspan font-weight="700">{k}</tspan> {esc(v)}', 13.5, 400, INK, raw=True)

    # lane 4: permanent -> M3 fail fast
    y, h = lanes[3]
    class_card(s, y, h, "slate", "ban", "Permanent", ["403 · 501", "no retry can help"])
    slate, slate_d, slate_t = C["slate"]
    s.card(ACT_X, y, ACT_W, h, fill=slate_t, stroke=slate, sw=1.6)
    s.badge(ACT_X + 12, y + 10, "M3", slate)
    s.text(ACT_X + 56, y + 26, "Fail fast", 15, 700, slate_d)
    s.icon("stop", ACT_X + ACT_W - 31, y + 9, 20, slate, 2.0)
    s.text(ACT_X + 14, y + 46, "stop and tell the user why", 13.5, 400, INK2)
    s.text(ACT_X + 14, y + 64, "also when the budget can't finish", 13.5, 400, INK2)


# ------------------------------------------------------------------ (c) the result
def panel_c(s: Svg):
    e2 = json.loads(NUMBERS.read_text())["exp2"]
    s.add(f'<rect x="888" y="16" width="296" height="528" rx="16" fill="{PANEL}"/>')
    s.panel_title(906, 50, "c", "Main result")
    s.text(906, 74, "60 tasks × 3 seeds · mixed faults", 13.5, 400, INK2)

    charts = [
        ("Task success (%)", "higher is better", {p: 100 * e2[p]["TSR"] for p in e2}, 100, "{:.1f}"),
        ("Tokens per success (k)", "lower is better", {p: e2[p]["cps_tokens"] / 1000 for p in e2}, 16, "{:.1f}"),
        ("Duplicate writes (%)", "lower is better", {p: 100 * e2[p]["DAR"] for p in e2}, 20, "{:.1f}"),
    ]
    x0, span = 954, 168
    y = 106
    for title, hint, vals, vmax, fmt in charts:
        s.text(906, y, title, 14.5, 700)
        s.text(1166, y, hint, 12, 400, INK2, "end", italic=True)
        by = y + 10
        for p in ["TVR", "B1", "B2", "B3"]:
            v = vals[p]
            ours = p == "TVR"
            w = max(3.0, span * v / vmax)
            col = C["blue"][0] if ours else "#c5cad3"
            s.text(944, by + 13.5, p, 13.5, 700 if ours else 400, INK if ours else INK2, "end")
            s.add(f'<rect x="{x0}" y="{by}" width="{w:.1f}" height="18" rx="4" fill="{col}"/>')
            s.text(x0 + w + 6, by + 13.5, fmt.format(v), 13.5, 700 if ours else 400,
                   C["blue"][1] if ours else INK2)
            by += 25
        y += 136

    s.card(906, 492, 260, 36, fill=C["blue"][2], stroke="#c9ddf7", rx=18, shadow=False)
    s.icon("check", 918, 501, 18, C["blue"][0], 2.2)
    s.text(943, 515, "Same model, same budget for all", 13, 700, C["blue"][1])


def build_full() -> str:
    s = Svg()
    s.add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
          f'font-family="{SANS}">')
    s.add("<title>TVR: Triage-and-Verify Recovery for tool-using LLM agents</title>")
    s.add(defs())
    s.add(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')
    panel_a(s)
    panel_b(s)
    panel_c(s)
    s.add("</svg>")
    return "\n".join(s.out) + "\n"


def build_method() -> str:
    """Panel (b) alone, without its title and backdrop, for the poster's Methodology block."""
    x, y, w, h = 388, 56, 472, 466
    s = Svg()
    s.add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="{x} {y} {w} {h}" '
          f'font-family="{SANS}">')
    s.add(defs())
    s.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#ffffff"/>')
    panel_b(s, background=False)
    s.add("</svg>")
    return "\n".join(s.out) + "\n"


if __name__ == "__main__":
    OUT_FULL.write_text(build_full())
    OUT_METHOD.parent.mkdir(parents=True, exist_ok=True)
    OUT_METHOD.write_text(build_method())
    print(f"wrote {OUT_FULL.relative_to(ROOT)} and {OUT_METHOD.relative_to(ROOT)}")
