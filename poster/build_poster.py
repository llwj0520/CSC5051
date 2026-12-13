"""Fill the course poster template (Google Slides export; its header reads "CSC6203 Large Language Models") with the
TVR poster.

    pip install python-pptx lxml Pillow
    python poster/build_poster.py                       # -> poster/TVR_poster.pptx
    soffice --headless --convert-to pdf --outdir poster poster/TVR_poster.pptx

Keeps the template's header, logo, title/author block, rules, section-header style, orange frames and footer; only
the content (text, method figure, native charts, tables, QR code) is replaced and the blocks are re-placed. All
numbers come from results/paper_assets/numbers.json (exp2 main, exp5 ablation, exp6 side effects).
Author names, student IDs and emails are filled into shape 95 from poster/authors.json (untracked) when it exists:
{"names": [...], "ids": [...], "emails": [...]}.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape

from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.oxml.ns import qn
from pptx.util import Pt

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "poster" / "template" / "Poster_LLM.pptx"
OUT = ROOT / "poster" / "TVR_poster.pptx"
FIG = {
    "method": ROOT / "poster" / "figures" / "tvr_method.png",
    "qr": ROOT / "poster" / "figures" / "qr_github.png",
}
NUMBERS = ROOT / "results" / "paper_assets" / "numbers.json"
POLICIES = ["B0", "B1", "B2", "B3", "TVR"]
COLOR = {"B0": "9C9C9C", "B1": "F47230", "B2": "00B894", "B3": "F2A600", "TVR": "257DE0"}
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
EMU = 914400
SERIF, SANS = "Times New Roman", "Arial"
ORANGE_LINE = "E6A40F"

# ---------------------------------------------------------------- content
TITLE = "TVR: Triage-and-Verify Recovery for Tool-Using LLM Agents"
# Optional and git-ignored, so names, student IDs and emails stay out of the public repo:
# {"names": ["..."], "ids": ["..."], "emails": ["..."]}. Without it the template placeholders are kept.
AUTHORS = ROOT / "poster" / "authors.json"

INTRO = [
    "Tool-using LLM agents act on real systems, and tool calls fail: rate limits, timeouts, invalid arguments, "
    "missing permissions. How the agent recovers decides whether the task succeeds, what it costs, and whether it "
    "leaves side effects such as a **double charge**.",
    "Simple recovery trades one risk for another. **Retrying blindly** (B1) is cheap but can repeat a write that has "
    "already landed. **Handing every error to the LLM** (B2, B3) is safer but spends an extra LLM call per error and "
    "runs out of budget more often.",
    "We propose **TVR (Triage-and-Verify Recovery)**, a ~160-line recovery layer between the LLM and its tools, "
    "built without any agent framework. It **triages** each error by type and tool kind, **verifies** the records "
    "before re-sending a write whose outcome is unknown, and **fails fast** on errors that cannot be fixed.",
    ("•", "**EntRecover-Bench-60**: 60 Chinese enterprise-office tasks (5 tiers, 30 with writes) in a SQLite sandbox "
          "with 9 deterministic, controlled fault types."),
    ("•", "**A harness** with dual budgets, state-diff judging, replayable JSONL traces and a failure taxonomy."),
    ("•", "**6,120 real runs** on DeepSeek: TVR has the highest success, the fewest tokens per success and "
          "no duplicate writes."),
]

MOTIVATION_TOP = ("**A timeout does not say whether a write happened.** In exp6, every write task gets a "
                  "504 Timeout *after* its first write has already landed; the agent only sees the error.")
MOTIVATION_MID = ("Blind retry (B1) finishes only 47% of these tasks and **charges twice in 40%** (¥10,069 extra). "
                  "TVR checks the records first: 100% success, no duplicates, and the fewest LLM calls of the "
                  "policies that succeed (4.07\u00a0vs\u00a05.07).")
TABLE_TITLE = "Each error class needs a different action"
TABLE = [
    ("Error class", "Examples", "Risk of a naive policy", "TVR action"),
    ("Transient", "429, 503, timeout on a read", "an extra LLM call per error", "retry in code, up to 2×"),
    ("Repairable", "400, 404, 422", "resending the same bad call", "typed error to the LLM, ≤\u00a02 repairs"),
    ("Uncertain write", "timeout or 500 on a write", "a duplicate write", "query records, then reconcile or retry once"),
    ("Permanent", "403, 501", "burning the budget", "stop and report"),
    ("Half-written", "partial write", "no policy can repair it", "stop for manual review"),
]
QR_LINES = ["Code, data and all 6,120 run traces", "github.com/llwj0520/CSC5051"]

METHOD = [
    "**Setup.** DeepSeek `deepseek-flash`, temperature 0. Every policy gets the same budget: 8 LLM calls and 10 "
    "tool calls per task. Faults are drawn per logical call from a fixed seed, so all policies face the same faults.",
    "**Baselines.** B0 stops at the first error. B1 retries the same call up to 2×. B2 returns a typed error to the "
    "LLM. B3 adds bounded repairs and fail-fast to B2.",
    "**Metrics.** Task success judged by the database state, tokens per success, duplicate writes, budget "
    "exhaustion; 95% bootstrap CIs and exact sign tests on paired runs.",
]
CAPTION_MAIN = "Main result (exp2): mixed faults, 60 tasks × 3 seeds"
CAPTION_ABL = "Ablation (exp5): remove one TVR module at a time"
CAPTION_SIDE = "exp6: timeout after the first write has landed (30 write tasks)"
RESULTS = [
    "On paired runs TVR wins **17:1 vs B1** and **10:2 vs B2/B3** (sign test p\u00a0<\u00a00.001, p\u00a0=\u00a00.039). Triage gives "
    "most of the savings; verification keeps writes safe without relying on the model.",
]


# ---------------------------------------------------------------- XML helpers
def emu(inches: float) -> int:
    return int(round(inches * EMU))


def rpr(size: float, bold=False, italic=False, font=SERIF, color: str | None = None, mono=False) -> str:
    face = "Courier New" if mono else font
    fill = f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>' if color else \
        '<a:solidFill><a:schemeClr val="dk1"/></a:solidFill>'
    return (f'<a:rPr lang="en-US" sz="{int(size * 100)}" b="{int(bold)}" i="{int(italic)}">{fill}'
            f'<a:latin typeface="{face}"/><a:ea typeface="{face}"/><a:cs typeface="{face}"/>'
            f'<a:sym typeface="{face}"/></a:rPr>')


def runs(markup: str, size: float, font=SERIF, bold=False, color=None) -> str:
    """**bold**, *italic*, `mono` -> a:r elements."""
    out = []
    for tok in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)", markup):
        if not tok:
            continue
        b, i, m, t = bold, False, False, tok
        if tok.startswith("**"):
            b, t = True, tok[2:-2]
        elif tok.startswith("*"):
            i, t = True, tok[1:-1]
        elif tok.startswith("`"):
            m, t = True, tok[1:-1]
        out.append(f"<a:r>{rpr(size, b, i, font, color, m)}<a:t>{escape(t)}</a:t></a:r>")
    return "".join(out)


def para(markup: str, size: float, align="l", font=SERIF, bullet=False, space_after=6, line=None, bold=False,
         color=None) -> str:
    bu = ('<a:buClr><a:schemeClr val="dk1"/></a:buClr><a:buSzPct val="80000"/>'
          f'<a:buFont typeface="{SERIF}"/><a:buChar char="●"/>') if bullet else "<a:buNone/>"
    mar = f'marL="{emu(0.32)}" indent="{-emu(0.24)}"' if bullet else 'marL="0" indent="0"'
    ln = f'<a:lnSpc><a:spcPct val="{int(line * 1000)}"/></a:lnSpc>' if line else ""
    return (f'<a:p xmlns:a="{A}"><a:pPr {mar} algn="{align}">{ln}<a:spcBef><a:spcPts val="0"/></a:spcBef>'
            f'<a:spcAft><a:spcPts val="{int(space_after * 100)}"/></a:spcAft>{bu}</a:pPr>'
            f'{runs(markup, size, font, bold, color)}</a:p>')


def shape(slide, sid: int):
    for sh in slide.shapes:
        if sh.shape_id == sid:
            return sh
    raise KeyError(sid)


def place(sh, x, y, w=None, h=None):
    sh.left, sh.top = emu(x), emu(y)
    if w is not None:
        sh.width = emu(w)
    if h is not None:
        sh.height = emu(h)


def set_text(sh, paragraphs: list[str], anchor="t", inset=0.12, autofit=False):
    body = sh._element.find(qn("p:txBody"))
    bpr = body.find(qn("a:bodyPr"))
    for k in ("lIns", "rIns"):
        bpr.set(k, str(emu(inset)))
    for k in ("tIns", "bIns"):
        bpr.set(k, str(emu(inset * 0.6)))
    bpr.set("anchor", anchor)
    for child in list(bpr):
        bpr.remove(child)
    etree.SubElement(bpr, qn("a:spAutoFit" if autofit else "a:noAutofit"))
    for p in body.findall(qn("a:p")):
        body.remove(p)
    for p in paragraphs or [para("", 10)]:
        body.append(etree.fromstring(p))


def set_header(sh, text: str):
    """Section header: keep the template's first run style (orange bold Arial), drop the rest."""
    p = sh._element.find(qn("p:txBody")).find(qn("a:p"))
    rs = p.findall(qn("a:r"))
    rs[0].find(qn("a:t")).text = text
    for r in rs[1:]:
        p.remove(r)


def set_picture(slide, pic, path: Path, x, y, w=None, h=None):
    _, rid = slide.part.get_or_add_image_part(str(path))
    pic._element.find(qn("p:blipFill")).find(qn("a:blip")).set(qn("r:embed"), rid)
    iw, ih = Image.open(path).size
    if w is not None and h is None:
        h = w * ih / iw
    elif h is not None and w is None:
        w = h * iw / ih
    place(pic, x, y, w, h)
    return h


def clone(slide, template_sid: int):
    """Copy a text box or table frame (keeps its styling) under a fresh shape id."""
    src = shape(slide, template_sid)._element
    new_sid = max(sh.shape_id for sh in slide.shapes) + 1
    el = copy.deepcopy(src)
    nv = el[0].find(qn("p:cNvPr"))
    nv.set("id", str(new_sid))
    nv.set("name", f"TVR {new_sid}")
    src.getparent().append(el)
    return shape(slide, new_sid)


def put_table(frame, x, y, widths, rows, size=15, align=None):
    gd = frame._element.find(qn("a:graphic")).find(qn("a:graphicData"))
    gd.remove(gd.find(qn("a:tbl")))
    gd.append(etree.fromstring(table_xml(rows, widths, size=size, align=align)))
    place(frame, x, y, sum(widths), 0.42 * len(rows))


def remove(slide, sid: int):
    el = shape(slide, sid)._element
    el.getparent().remove(el)


def bar_chart(slide, x, y, w, h, title: str, values: dict[str, float], fmt: str, vmax: float):
    """Native column chart, one bar per policy in its fixed color, value labels on top, no value axis."""
    cd = CategoryChartData()
    cd.categories = POLICIES
    cd.add_series(title, [values[p] for p in POLICIES])
    ch = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, emu(x), emu(y), emu(w), emu(h), cd).chart
    ch.font.name, ch.font.size = SANS, Pt(13)
    ch.has_legend = False
    ch.has_title = True
    tp = ch.chart_title.text_frame.paragraphs[0]
    tp.text = title
    tp.runs[0].font.size, tp.runs[0].font.bold, tp.runs[0].font.name = Pt(14), True, SANS
    plot = ch.plots[0]
    plot.gap_width, plot.vary_by_categories = 55, False
    for i, p in enumerate(POLICIES):
        pt = plot.series[0].points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = RGBColor.from_string(COLOR[p])
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format, dl.number_format_is_linked = fmt, False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.size, dl.font.name = Pt(13), SANS
    va = ch.value_axis
    va.minimum_scale, va.maximum_scale = 0, vmax
    va.has_major_gridlines = False
    va.visible = False
    ca = ch.category_axis
    ca.tick_labels.font.size, ca.tick_labels.font.name = Pt(13), SANS
    ca.format.line.color.rgb = RGBColor.from_string("C2C2C2")
    return ch


def chart_row(slide, x, y, w, h, specs):
    gap = 0.12
    cw = (w - gap * (len(specs) - 1)) / len(specs)
    for i, spec in enumerate(specs):
        bar_chart(slide, x + i * (cw + gap), y, cw, h, *spec)


def table_xml(rows, widths, size=15, align=None) -> str:
    def ln(tag, color, w):
        return (f'<a:{tag} w="{emu(w / 72)}" cap="flat" cmpd="sng"><a:solidFill><a:srgbClr val="{color}"/>'
                f'</a:solidFill><a:prstDash val="solid"/></a:{tag}>')
    out = [f'<a:tbl xmlns:a="{A}"><a:tblPr><a:noFill/></a:tblPr><a:tblGrid>']
    out += [f'<a:gridCol w="{emu(w)}"/>' for w in widths]
    out.append("</a:tblGrid>")
    last = len(rows) - 1
    for i, row in enumerate(rows):
        out.append(f'<a:tr h="{emu(0.42)}">')
        for j, text in enumerate(row):
            head = i == 0
            top = ln("lnT", "000000", 1.5) if head else ln("lnT", "D0D0D0", 0.75)
            bottom = ln("lnB", "000000", 1.5 if i == last else 1.0) if head or i == last else ln("lnB", "D0D0D0", 0.75)
            markup = f"**{text}**" if head or j == 0 else text
            al = (align or ["l"] * len(row))[j]
            out.append(
                f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>{para(markup, size, al, space_after=0)}</a:txBody>'
                f'<a:tcPr marL="{emu(0.06)}" marR="{emu(0.06)}" marT="{emu(0.04)}" marB="{emu(0.04)}" anchor="ctr">'
                f'<a:lnL w="0"><a:noFill/></a:lnL><a:lnR w="0"><a:noFill/></a:lnR>{top}{bottom}'
                f'<a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill></a:tcPr></a:tc>')
        out.append("</a:tr>")
    out.append("</a:tbl>")
    return "".join(out)


def fill_authors(sh, info: dict) -> None:
    """Template block: an empty line, then Authors / Student IDs / Email, each a bold label run + value runs."""
    paras = sh._element.find(qn("p:txBody")).findall(qn("a:p"))
    for p, label, key in zip(paras[1:4], ["Authors: ", "Student IDs: ", "Email: "], ["names", "ids", "emails"]):
        runs = p.findall(qn("a:r"))
        runs[0].find(qn("a:t")).text = label
        runs[1].find(qn("a:t")).text = ", ".join(info[key])
        for r in runs[2:]:
            p.remove(r)


# ---------------------------------------------------------------- build
def build() -> None:
    prs = Presentation(str(TEMPLATE))
    s = prs.slides[0]

    # header: title (keep run style); authors block 95 from poster/authors.json if present
    t = shape(s, 94)._element.find(qn("p:txBody")).find(qn("a:p")).find(qn("a:r"))
    t.find(qn("a:t")).text = TITLE
    if AUTHORS.exists():
        fill_authors(shape(s, 95), json.loads(AUTHORS.read_text(encoding="utf-8")))

    L_X, L_W = 0.237, 7.938          # left column (template geometry)
    R_X, R_W = 8.428, 7.873          # right column
    PAD = 0.15

    N = json.loads(NUMBERS.read_text())
    e2, e6, e5 = N["exp2"], N["exp6"]["POST_EXEC_TIMEOUT"], N["exp5"]

    # ---- left: Introduction
    set_header(shape(s, 98), "Introduction")
    intro = []
    for item in INTRO:
        if isinstance(item, tuple):
            intro.append(para(item[1], 19, bullet=True, space_after=4))
        else:
            intro.append(para(item, 19, align="just", space_after=8))
    place(shape(s, 99), L_X, 4.012, L_W, 6.85)
    set_text(shape(s, 99), intro)

    # ---- left: Motivation
    mot_y = 11.10
    set_header(shape(s, 114), "Motivation")
    place(shape(s, 114), L_X, mot_y, L_W)
    frame_top = mot_y + 0.86
    place(shape(s, 89), L_X, frame_top, L_W, 22.85 - frame_top)
    set_text(shape(s, 89), [])
    ix, iw = L_X + PAD, L_W - 2 * PAD

    top_txt = clone(s, 112)
    place(top_txt, ix, frame_top + 0.06, iw, 0.98)
    set_text(top_txt, [para(MOTIVATION_TOP, 19, align="just", space_after=0)], inset=0.04)
    y = frame_top + 1.08
    chart_row(s, ix, y, iw, 2.55, [
        ("Task success, %", {p: 100 * e6[p]["TSR"] for p in POLICIES}, '0', 122),
        ("Duplicate writes, %", {p: 100 * e6[p]["DAR"] for p in POLICIES}, '0', 50),
        ("LLM calls per run", {p: e6[p]["llm"] for p in POLICIES}, '0.00', 6.3),
    ])
    y += 2.62
    mid_txt = clone(s, 112)
    place(mid_txt, ix, y, iw, 1.30)
    set_text(mid_txt, [para(MOTIVATION_MID, 19, align="just", space_after=0)], inset=0.04)
    y += 1.40
    tt = clone(s, 112)
    place(tt, ix, y, iw, 0.4)
    set_text(tt, [para(f"**{TABLE_TITLE}**", 19, align="ctr", space_after=0)], inset=0.04)
    y += 0.46
    put_table(shape(s, 116), ix, y, [1.42, 1.78, 1.98, iw - 1.42 - 1.78 - 1.98], TABLE)
    y_qr = 21.62
    set_picture(s, shape(s, 117), FIG["qr"], ix + 0.15, y_qr, 1.1, 1.1)
    lab = shape(s, 118)
    place(lab, ix + 1.4, y_qr + 0.12, iw - 1.5, 0.9)
    set_text(lab, [para(QR_LINES[0], 20, space_after=2), para(f"**{QR_LINES[1]}**", 20, space_after=0)], inset=0.04)
    for sid in (119, 120, 115, 110, 111):   # second QR + label, template pictures we no longer use
        remove(s, sid)

    # ---- right: Methodology
    set_header(shape(s, 100), "Methodology")
    fig_w = 6.95
    fig_h = set_picture(s, shape(s, 109), FIG["method"], R_X + (R_W - fig_w) / 2, 3.98, fig_w)
    m_top = 3.98 + fig_h + 0.12
    place(shape(s, 101), R_X, m_top, R_W, 14.27 - m_top)
    set_text(shape(s, 101), [para(p, 18, align="just", space_after=6) for p in METHOD])

    # ---- right: Results
    res_y = 14.50
    set_header(shape(s, 108), "Results")
    place(shape(s, 108), R_X, res_y, R_W)
    r_top = res_y + 0.86
    place(shape(s, 90), R_X, r_top, R_W, 22.85 - r_top)
    set_text(shape(s, 90), [para(p, 18, align="just", space_after=0) for p in RESULTS], anchor="b")
    rx, rw = R_X + PAD, R_W - 2 * PAD
    cap1 = shape(s, 112)
    place(cap1, rx, r_top + 0.05, rw, 0.42)
    set_text(cap1, [para(CAPTION_MAIN, 18, align="ctr", font=SANS, bold=True, space_after=0)], inset=0.04)
    y = r_top + 0.50
    chart_row(s, rx, y, rw, 2.45, [
        ("Task success, %", {p: 100 * e2[p]["TSR"] for p in POLICIES}, '0.0', 112),
        ("Tokens per success", {p: e2[p]["cps_tokens"] / 1000 for p in POLICIES}, '0.0"k"', 18),
        ("Duplicate writes, %", {p: 100 * e2[p]["DAR"] for p in POLICIES}, '0.0', 21),
    ])
    y += 2.53
    cap2 = shape(s, 113)
    place(cap2, rx, y, rw, 0.42)
    set_text(cap2, [para(CAPTION_ABL, 18, align="ctr", font=SANS, bold=True, space_after=0)], inset=0.04)
    y += 0.48
    full = e5["TVR"]

    def delta(v, ref, kind):
        d = v - ref
        if kind == "pp":
            return "±0" if abs(d) < 1e-9 else f"{100 * d:+.1f} pp".replace("-", "−")
        return "±0" if abs(d / ref) < 0.005 else f"{100 * d / ref:+.0f}%".replace("-", "−")

    abl = [("Variant", "Success", "Tokens/success", "Out of budget"),
           ("Full TVR", f"{100 * full['TSR']:.1f}%", f"{full['cps_tokens'] / 1000:.1f}k", f"{100 * full['BER']:.1f}%")]
    for key, label in [("TVR-noTriage", "w/o Triage (M1)"), ("TVR-noVerify", "w/o Verify (M2)"),
                       ("TVR-noFailFast", "w/o Fail-fast (M3)"), ("TVR+Idem", "+ Idempotency key (M4)")]:
        v = e5[key]
        abl.append((label, f"{100 * v['TSR']:.1f}% ({delta(v['TSR'], full['TSR'], 'pp')})",
                    f"{v['cps_tokens'] / 1000:.1f}k ({delta(v['cps_tokens'], full['cps_tokens'], 'rel')})",
                    f"{100 * v['BER']:.1f}%"))
    put_table(clone(s, 116), rx, y, [2.55, 1.8, 1.65, rw - 2.55 - 1.8 - 1.65], abl, size=14,
              align=["l", "ctr", "ctr", "ctr"])

    # drop the template's now-unreferenced pictures and links so they are not shipped inside the file
    xml = etree.tostring(s._element).decode()
    for rid, rel in list(s.part.rels.items()):
        if rel.reltype.rsplit("/", 1)[-1] in ("image", "hyperlink") and f'"{rid}"' not in xml:
            s.part.drop_rel(rid)

    prs.save(str(OUT))
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    build()
