#!/usr/bin/env python3
"""Convert an academic manuscript Markdown file into an AM-style publication Word (.docx).

Reuses Pandoc OMML, VisualTeX MathType MTEF cleanup, and 4:4:4 JPEG figure resampling from
sibling `md2word_rl.py` (cross-platform: Windows & macOS) with Acta Materialia 2026 revised
manuscript conventions:
    - A4 portrait (21.0 x 29.7 cm), 2.54 cm top/bottom, 3.175 cm left/right (14.65 cm usable).
    - Times New Roman 12 pt (eastAsia SimSun), justified body with 0.85 cm first-line indent
      and 21.0 pt exact fixed line spacing (safe for inline MathType OLEs like b_{30°}/b_{90°};
      Page 1 pure-text Abstract/Keywords use 16.5 pt exact so Cover+Abstract+Keywords fit Page 1).
    - Major structural page breaks before `1. Introduction`, `Table`, `Figures` + each Fig. 2+,
      and `References`.
    - Revision highlighting mode:
        * yellow (default, matching AM 2026 revised manuscript): black text + yellow highlight
          (<w:highlight w:val="yellow"/>) on revised spans. Note: VisualTeX OMML->MathType OLE
          rebuilds <w:r><w:object> and drops OMML inner <w:highlight>; prose keeps yellow highlight.
        * blue: #0070C0 blue font on revised text/math.
        * none: clean black manuscript.

Usage:
    python md2word_manuscript.py -input <manuscript.md> -output <out.docx> \
        [-highlight_mode yellow|blue|none] [-line_spacing_pt 21.0] \
        [-img_dpi 300] [-img_codec jpeg|png] [-img_quality 85]
"""

from __future__ import annotations

import argparse
import io
import re
import sys
from pathlib import Path
from typing import Any

from PIL import Image
from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from lxml import etree

Image.MAX_IMAGE_PIXELS = None

# Import sibling md2word_rl.py portably (works on Windows, macOS, and Linux)
PATH_SKILL_SCRIPTS = Path(__file__).resolve().parent
if str(PATH_SKILL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(PATH_SKILL_SCRIPTS))

import md2word_rl as rlw  # noqa: E402

# ============ 📍 constants ============
RGB_BLACK = RGBColor(0x00, 0x00, 0x00)
RGB_BLUE = RGBColor(0x00, 0x70, 0xC0)
WORD_NS = rlw.WORD_NS
MATH_NS = rlw.MATH_NS

RE_MS_TOKEN = re.compile(
    r"(<span\s+style=\"color:([#A-Za-z0-9]+)\">|"
    r"</span>|"
    r"<sup>|</sup>|<sub>|</sub>|"
    r"<i>|</i>|<b>|</b>|<u>|</u>|"
    r"\\\*|"
    r"<([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})>|"
    r"\*\*\*|"
    r"\*\*|"
    r"(?<!\*)\*(?!\*)|"
    r"(?<!\\)\$[^$\n]+(?<!\\)\$)"
)

RE_IMG_MD = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)$")
RE_IMG_HTML = re.compile(r'^<img\s+[^>]*src="([^"]+)"[^>]*>$')
RE_DISPLAY_EQ = re.compile(r"^\$\$\s*(.+?)\s*\$\$$", flags=re.S)
RE_EQ_TAG = re.compile(r"\\tag\{([^}]+)\}\s*$")


# ============ 🛠️ XML & styling helpers ============
def apply_run_highlight(run_or_rpr, highlight_val: str | None) -> None:
    """Insert <w:highlight w:val="..."/> in schema-valid CT_RPr order (after sz/szCs, before u/vertAlign)."""
    if not highlight_val:
        return
    rpr = run_or_rpr._r.get_or_add_rPr() if hasattr(run_or_rpr, "_r") else run_or_rpr
    old_hl = rpr.find(qn("w:highlight"))
    if old_hl is not None:
        rpr.remove(old_hl)
    hl = OxmlElement("w:highlight")
    hl.set(qn("w:val"), highlight_val)
    set_before = {
        qn("w:rStyle"), qn("w:rFonts"), qn("w:b"), qn("w:bCs"), qn("w:i"), qn("w:iCs"),
        qn("w:caps"), qn("w:smallCaps"), qn("w:strike"), qn("w:dstrike"), qn("w:outline"),
        qn("w:shadow"), qn("w:emboss"), qn("w:imprint"), qn("w:noProof"), qn("w:snapToGrid"),
        qn("w:vanish"), qn("w:webHidden"), qn("w:color"), qn("w:spacing"), qn("w:w"),
        qn("w:kern"), qn("w:position"), qn("w:sz"), qn("w:szCs"),
    }
    insert_idx = 0
    for idx, child in enumerate(list(rpr)):
        if child.tag in set_before:
            insert_idx = idx + 1
        else:
            break
    rpr.insert(insert_idx, hl)


def style_omml_with_highlight(
    om_raw: etree._Element,
    latex_expr: str,
    color: RGBColor = RGB_BLACK,
    highlight_val: str | None = None,
    size_pt: float = 12.0,
) -> etree._Element:
    """Polish Pandoc OMML via sibling md2word_rl (including U+200B/U+2001 cleanup) and attach highlight."""
    om = rlw.style_omml_element(om_raw, latex_expr=latex_expr, color=color, underline=False, size_pt=size_pt)
    if highlight_val:
        for wrpr in om.findall(f".//{{{WORD_NS}}}rPr"):
            apply_run_highlight(wrpr, highlight_val)
    return om


def emit_text(
    para,
    text: str,
    size_pt: float = 12.0,
    color: RGBColor = RGB_BLACK,
    bold: bool = False,
    italic: bool = False,
    underline: bool = False,
    vert_align: str | None = None,
    highlight_val: str | None = None,
) -> None:
    """Emit TNR run(s), converting stray Unicode sub/sup to native w:vertAlign and applying highlight."""
    if not text:
        return
    lbuf: list[str] = []
    for ch in text:
        if ch in rlw.DICT_FORBIDDEN_UNI_SUBSUP and vert_align is None:
            if lbuf:
                run = para.add_run("".join(lbuf))
                rlw.set_run_font(run, size_pt=size_pt, color=color, bold=bold, italic=italic, underline=underline)
                apply_run_highlight(run, highlight_val)
                lbuf = []
            base_ch, va = rlw.DICT_FORBIDDEN_UNI_SUBSUP[ch]
            run = para.add_run(base_ch)
            rlw.set_run_font(
                run, size_pt=size_pt, color=color, bold=bold, italic=italic, underline=underline, vert_align=va
            )
            apply_run_highlight(run, highlight_val)
        else:
            lbuf.append(ch)
    if lbuf:
        run = para.add_run("".join(lbuf))
        rlw.set_run_font(
            run, size_pt=size_pt, color=color, bold=bold, italic=italic, underline=underline, vert_align=vert_align
        )
        apply_run_highlight(run, highlight_val)


def emit_plain_scalar(
    para,
    latex_expr: str,
    size_pt: float = 12.0,
    color: RGBColor = RGB_BLACK,
    bold: bool = False,
    italic: bool = False,
    underline: bool = False,
    highlight_val: str | None = None,
) -> None:
    """Render bare scalar/unit/plain upright tokens in TNR with native vertAlign + highlight."""
    s = latex_expr.strip()
    if rlw.RE_PLAIN_UPRIGHT_MATH.match(s):
        txt = re.sub(r"^\\(?:mathrm|text)\{(.*)\}$", r"\1", s)
        emit_text(para, txt, size_pt, color, bold, italic, underline, None, highlight_val)
        return
    m = rlw.RE_PURE_SCALAR.match(s)
    if not m:
        rlw.fail(f"Unexpected plain scalar expression: ${s}$")
    prefix = m.group("prefix") or ""
    num = m.group("num") or ""
    suffix = m.group("suffix") or ""
    dict_prefix = {
        "-": "\u2212", "\u2212": "\u2212", "+": "+", "<": "< ", ">": "> ",
        r"\ge": "\u2265 ", r"\geq": "\u2265 ", r"\le": "\u2264 ", r"\leq": "\u2264 ",
    }
    p_txt = dict_prefix.get(prefix, prefix)
    num_txt = re.sub(r"\s*\\text\{([\u2013\-])\}\s*", r"\1", num)
    emit_text(para, p_txt + num_txt, size_pt, color, bold, italic, underline, None, highlight_val)
    if not suffix:
        return
    if suffix == r"\%":
        emit_text(para, "%", size_pt, color, bold, italic, underline, None, highlight_val)
    elif suffix == r"\times":
        emit_text(para, "\u00d7", size_pt, color, bold, italic, underline, None, highlight_val)
    elif suffix == r"^\circ":
        emit_text(para, "\u00b0", size_pt, color, bold, italic, underline, None, highlight_val)
    else:
        m_u = re.match(r"^\\text\{(.*?)\}(?:\^(?:\{(-?\d+)\}|(-?\d+)))?$", suffix)
        if not m_u:
            rlw.fail(f"Cannot parse unit suffix in ${s}$")
        unit_txt = m_u.group(1).replace(r"\AA", "\u00c5")
        exp_txt = m_u.group(2) or m_u.group(3)
        emit_text(para, unit_txt, size_pt, color, bold, italic, underline, None, highlight_val)
        if exp_txt:
            emit_text(para, exp_txt.replace("-", "\u2212"), size_pt, color, bold, italic, underline, "sup", highlight_val)


def collect_all_formulas(lblock: list[dict[str, Any]]) -> list[tuple[str, bool]]:
    """Pre-scan all parsed manuscript blocks to gather every unique formula for one Pandoc batch call."""
    lformula: list[tuple[str, bool]] = []

    def _scan_inline(txt: str) -> None:
        for m in RE_MS_TOKEN.finditer(txt):
            tok = m.group(0)
            if tok.startswith("$") and tok.endswith("$") and len(tok) >= 2:
                expr_clean, _ = rlw.strip_math_color_wrapper(tok[1:-1])
                if not rlw.is_plain_body_math(expr_clean):
                    core, _ = rlw.split_trailing_angstrom(expr_clean)
                    lformula.append((core, False))

    for blk in lblock:
        kind = blk["kind"]
        if kind == "display_eq":
            lformula.append((blk["expr"], True))
        elif kind == "table":
            for row in blk["rows"]:
                for cell in row:
                    _scan_inline(cell)
        elif "text" in blk:
            _scan_inline(blk["text"])
    return lformula


def append_rich_ms_text(
    para,
    text: str,
    dict_omml: dict[tuple[str, bool], etree._Element],
    highlight_mode: str = "yellow",
    size_pt: float = 12.0,
    base_bold: bool = False,
    base_italic: bool = False,
) -> None:
    """Parse manuscript inline Markdown/HTML/LaTeX into schema-valid runs and OMML equations."""
    lrev_stack = [False]
    bold = base_bold
    italic = base_italic
    underline = False
    vert_align: str | None = None

    def _cur_style(force_rev: bool = False) -> tuple[RGBColor, str | None]:
        is_rev = force_rev or lrev_stack[-1]
        if not is_rev or highlight_mode == "none":
            return RGB_BLACK, None
        if highlight_mode == "yellow":
            return RGB_BLACK, "yellow"
        return RGB_BLUE, None

    pos = 0
    for m in RE_MS_TOKEN.finditer(text):
        if m.start() > pos:
            col, hl = _cur_style()
            emit_text(para, text[pos : m.start()], size_pt, col, bold, italic, underline, vert_align, hl)
        tok = m.group(0)
        pos = m.end()

        if tok.startswith("<span"):
            lrev_stack.append(True)
        elif tok == "</span>":
            if len(lrev_stack) > 1:
                lrev_stack.pop()
        elif tok == "<sup>":
            vert_align = "sup"
        elif tok == "</sup>":
            vert_align = None
        elif tok == "<sub>":
            vert_align = "sub"
        elif tok == "</sub>":
            vert_align = None
        elif tok == "<i>":
            italic = True
        elif tok == "</i>":
            italic = base_italic
        elif tok == "<b>":
            bold = True
        elif tok == "</b>":
            bold = base_bold
        elif tok == "<u>":
            underline = True
        elif tok == "</u>":
            underline = False
        elif tok == r"\*":
            col, hl = _cur_style()
            emit_text(para, "*", size_pt, col, bold, italic, underline, vert_align, hl)
        elif tok.startswith("<") and tok.endswith(">") and "@" in tok:
            email = m.group(3)
            col, hl = _cur_style()
            emit_text(para, email, size_pt, col, bold, italic, underline, vert_align, hl)
        elif tok == "***":
            bold = not bold
            italic = not italic
        elif tok == "**":
            bold = not bold
        elif tok == "*":
            italic = not italic
        elif tok.startswith("$") and tok.endswith("$"):
            expr_clean, col_spec = rlw.strip_math_color_wrapper(tok[1:-1])
            col, hl = _cur_style(force_rev=bool(col_spec))
            if rlw.is_plain_body_math(expr_clean):
                emit_plain_scalar(para, expr_clean, size_pt, col, bold, italic, underline, hl)
            else:
                core, suffix_ang = rlw.split_trailing_angstrom(expr_clean)
                key = (core.strip(), False)
                if key not in dict_omml:
                    rlw.fail(f"Inline formula missing from OMML cache: ${key[0]}$")
                om = style_omml_with_highlight(
                    dict_omml[key], latex_expr=key[0], color=col, highlight_val=hl, size_pt=size_pt
                )
                para._p.append(om)
                if suffix_ang:
                    emit_text(para, suffix_ang, size_pt, col, bold, italic, underline, vert_align, hl)

    if pos < len(text):
        col, hl = _cur_style()
        emit_text(para, text[pos:], size_pt, col, bold, italic, underline, vert_align, hl)


# ============ 📄 Markdown parser ============
def parse_manuscript_md(path_md: Path) -> list[dict[str, Any]]:
    """Parse manuscript.md (with YAML frontmatter, headings, equations, pipe tables, figures, refs)."""
    raw = path_md.read_text(encoding="utf-8").replace("\r\n", "\n")
    if raw.startswith("---\n"):
        end_fm = raw.find("\n---\n", 4)
        if end_fm != -1:
            raw = raw[end_fm + 5 :]

    lline = raw.splitlines()
    lblock: list[dict[str, Any]] = []
    section_ctx = "front"
    i = 0
    n = len(lline)

    while i < n:
        line = lline[i].strip()
        if not line:
            i += 1
            continue

        if line.startswith("|") and line.endswith("|"):
            lraw_rows: list[list[str]] = []
            while i < n and lline[i].strip().startswith("|") and lline[i].strip().endswith("|"):
                row_s = lline[i].strip()
                cells = [c.strip() for c in row_s.strip("|").split("|")]
                if not all(re.match(r"^:?-{2,}:?$", c) for c in cells if c):
                    lraw_rows.append(cells)
                i += 1
            lblock.append({"kind": "table", "rows": lraw_rows, "ctx": section_ctx})
            continue

        if line.startswith("$$"):
            eq_lines = [line]
            while not (len(eq_lines) > 1 and eq_lines[-1].endswith("$$")) and not (
                len(eq_lines) == 1 and len(line) > 4 and line.endswith("$$")
            ):
                i += 1
                if i >= n:
                    break
                eq_lines.append(lline[i].strip())
            full_eq = "\n".join(eq_lines)
            m_eq = RE_DISPLAY_EQ.match(full_eq)
            if not m_eq:
                rlw.fail(f"Malformed display equation: {full_eq[:80]}")
            inner = m_eq.group(1).strip()
            tag_num = ""
            m_tag = RE_EQ_TAG.search(inner)
            if m_tag:
                tag_num = m_tag.group(1).strip()
                inner = inner[: m_tag.start()].strip()
            expr_clean, col_spec = rlw.strip_math_color_wrapper(inner)
            lblock.append(
                {"kind": "display_eq", "expr": expr_clean, "tag": tag_num, "is_rev": bool(col_spec), "ctx": section_ctx}
            )
            i += 1
            continue

        m_img = RE_IMG_MD.match(line)
        if m_img:
            lblock.append({"kind": "image", "rel_path": m_img.group(2).strip(), "ctx": section_ctx})
            i += 1
            continue
        m_img_html = RE_IMG_HTML.match(line)
        if m_img_html:
            lblock.append({"kind": "image", "rel_path": m_img_html.group(1).strip(), "ctx": section_ctx})
            i += 1
            continue

        if line.startswith("# "):
            lblock.append({"kind": "title", "text": line[2:].strip(), "ctx": "front"})
            i += 1
            continue
        if line.startswith("## "):
            h_txt = line[3:].strip()
            h_plain = re.sub(r"<[^>]+>", "", h_txt).strip().lower()
            if h_plain.startswith("abstract"):
                section_ctx = "abstract"
            elif h_plain.startswith("keywords"):
                section_ctx = "keywords"
            elif h_plain.startswith("table"):
                section_ctx = "table"
            elif h_plain.startswith("figures"):
                section_ctx = "figures"
            elif h_plain.startswith("references"):
                section_ctx = "references"
            else:
                section_ctx = "body"
            lblock.append({"kind": "h1", "text": h_txt, "ctx": section_ctx})
            i += 1
            continue
        if line.startswith("### "):
            h_txt = line[4:].strip()
            h_plain = re.sub(r"[*_]|<[^>]+>", "", h_txt).strip()
            if h_plain.startswith("Table "):
                lblock.append({"kind": "table_caption", "text": h_txt, "ctx": section_ctx})
            elif h_plain.startswith("Fig. ") or h_plain.startswith("Figure "):
                lblock.append({"kind": "fig_caption", "text": h_txt, "ctx": section_ctx})
            else:
                lblock.append({"kind": "h2", "text": h_txt, "ctx": section_ctx})
            i += 1
            continue
        if line.startswith("#### "):
            lblock.append({"kind": "h3", "text": line[5:].strip(), "ctx": section_ctx})
            i += 1
            continue

        lblock.append({"kind": "para", "text": line, "ctx": section_ctx})
        i += 1

    return lblock


# ============ 🎨 document builders ============
def configure_ms_styles(doc: Document, fixed_line_pt: float) -> None:
    """Configure AM-style manuscript typography with schema-valid fixed line spacing and clean headings."""
    rlw.configure_base_styles(doc, fixed_line_pt=fixed_line_pt)

    def _set_heading(
        style_name: str,
        size_pt: float,
        bold: bool,
        italic: bool,
        before_pt: float,
        after_pt: float,
        keep_next: bool,
        keep_tog: bool = False,
    ) -> None:
        st = doc.styles[style_name]
        st.font.name = "Times New Roman"
        st.font.size = Pt(size_pt)
        st.font.color.rgb = RGB_BLACK
        st.font.bold = bold
        st.font.italic = italic
        st.font.underline = False
        pf = st.paragraph_format
        pf.alignment = WD_ALIGN_PARAGRAPH.LEFT if keep_next else WD_ALIGN_PARAGRAPH.JUSTIFY
        pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        pf.line_spacing = Pt(fixed_line_pt)
        pf.space_before = Pt(before_pt)
        pf.space_after = Pt(after_pt)
        pf.keep_with_next = keep_next
        pf.keep_together = keep_tog

    _set_heading("Heading 1", size_pt=14.0, bold=True, italic=False, before_pt=12.0, after_pt=6.0, keep_next=True)
    _set_heading("Heading 2", size_pt=12.0, bold=True, italic=False, before_pt=8.0, after_pt=4.0, keep_next=True)
    _set_heading("Heading 3", size_pt=12.0, bold=False, italic=False, before_pt=4.0, after_pt=4.0, keep_next=False, keep_tog=True)


def set_cell_borders(cell, **kwargs) -> None:
    """Set individual table cell borders in strict CT_TcPr and CT_TcBorders (top, left, bottom, right) order."""
    tcpr = cell._tc.get_or_add_tcPr()
    tcb = tcpr.find(qn("w:tcBorders"))
    if tcb is None:
        tcb = OxmlElement("w:tcBorders")
        set_before = {qn("w:cnfStyle"), qn("w:tcW"), qn("w:gridSpan"), qn("w:hMerge"), qn("w:vMerge")}
        ins_idx = 0
        for idx, ch in enumerate(list(tcpr)):
            if ch.tag in set_before:
                ins_idx = idx + 1
            else:
                break
        tcpr.insert(ins_idx, tcb)
    for edge in ("top", "left", "bottom", "right"):
        if edge not in kwargs:
            continue
        spec = kwargs[edge]
        old_el = tcb.find(qn(f"w:{edge}"))
        if old_el is not None:
            tcb.remove(old_el)
        el = OxmlElement(f"w:{edge}")
        if spec is None:
            el.set(qn("w:val"), "nil")
        else:
            val, sz, color = spec
            el.set(qn("w:val"), val)
            el.set(qn("w:sz"), str(sz))
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), color)
        tcb.append(el)


def set_table_borderless(tbl) -> None:
    """Insert borderless w:tblBorders in strict CT_TblPr order (before w:shd/w:tblLayout/w:tblLook)."""
    tblpr = tbl._tbl.tblPr
    tb = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'  <w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'  <w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'  <w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'  <w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'  <w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'  <w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'</w:tblBorders>'
    )
    old = tblpr.find(qn("w:tblBorders"))
    if old is not None:
        tblpr.remove(old)
    set_before = {
        qn("w:tblStyle"), qn("w:tblpPr"), qn("w:tblOverlap"), qn("w:bidiVisual"),
        qn("w:tblStyleRowBandSize"), qn("w:tblStyleColBandSize"), qn("w:tblW"),
        qn("w:jc"), qn("w:tblCellSpacing"), qn("w:tblInd"),
    }
    ins_idx = 0
    for idx, ch in enumerate(list(tblpr)):
        if ch.tag in set_before:
            ins_idx = idx + 1
        else:
            break
    tblpr.insert(ins_idx, tb)


def set_table_zero_cell_margins(tbl) -> None:
    """Zero out horizontal cell padding on display-equation tables so wide equations stay single-line."""
    tblpr = tbl._tbl.tblPr
    tcm = parse_xml(
        f'<w:tblCellMar {nsdecls("w")}>'
        f'  <w:left w:w="0" w:type="dxa"/>'
        f'  <w:right w:w="0" w:type="dxa"/>'
        f'</w:tblCellMar>'
    )
    old = tblpr.find(qn("w:tblCellMar"))
    if old is not None:
        tblpr.remove(old)
    set_after = {qn("w:tblLook"), qn("w:tblCaption"), qn("w:tblDescription")}
    ins_idx = len(tblpr)
    for idx, ch in enumerate(list(tblpr)):
        if ch.tag in set_after:
            ins_idx = idx
            break
    tblpr.insert(ins_idx, tcm)


def append_numbered_display_eq(
    doc: Document,
    expr: str,
    tag: str,
    is_rev: bool,
    dict_omml: dict[tuple[str, bool], etree._Element],
    highlight_mode: str,
) -> None:
    """Render display equation centered + right-aligned (N) in a single-row borderless table (SINGLE spacing)."""
    key = (expr.strip(), True)
    if key not in dict_omml:
        rlw.fail(f"Display equation missing from OMML cache: $${key[0]}$$")

    col = RGB_BLUE if (is_rev and highlight_mode == "blue") else RGB_BLACK
    hl = "yellow" if (is_rev and highlight_mode == "yellow") else None

    tbl = doc.add_table(rows=1, cols=3)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    set_table_borderless(tbl)
    set_table_zero_cell_margins(tbl)

    lwidths = [Cm(0.85), Cm(12.95), Cm(0.85)]
    for idx, w in enumerate(lwidths):
        cell = tbl.rows[0].cells[idx]
        cell.width = w
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        para = cell.paragraphs[0]
        rlw.configure_paragraph(
            para,
            align=WD_ALIGN_PARAGRAPH.RIGHT if idx == 2 else WD_ALIGN_PARAGRAPH.CENTER,
            fixed_line_pt=None,
            space_before_pt=4.0,
            space_after_pt=4.0,
        )

    p_eq = tbl.rows[0].cells[1].paragraphs[0]
    om_para = etree.Element(f"{{{MATH_NS}}}oMathPara")
    om = style_omml_with_highlight(dict_omml[key], latex_expr=key[0], color=col, highlight_val=hl, size_pt=12.0)
    om_para.append(om)
    p_eq._p.append(om_para)

    if tag:
        p_tag = tbl.rows[0].cells[2].paragraphs[0]
        emit_text(p_tag, f"({tag})", size_pt=12.0, color=col, highlight_val=hl)


def append_academic_table(
    doc: Document,
    lrows: list[list[str]],
    dict_omml: dict[tuple[str, bool], etree._Element],
    highlight_mode: str,
) -> None:
    """Render pipe table with clean three-line publication styling, dropping blank spacer columns."""
    if not lrows:
        return
    n_cols_raw = max(len(r) for r in lrows)
    lkeep_cols = [c for c in range(n_cols_raw) if any(c < len(r) and r[c].strip() != "" for r in lrows)]
    lclean = [[r[c] if c < len(r) else "" for c in lkeep_cols] for r in lrows]
    n_rows, n_cols = len(lclean), len(lclean[0])

    tbl = doc.add_table(rows=n_rows, cols=n_cols)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    set_table_borderless(tbl)

    first_w = 2.85
    other_w = (rlw.USABLE_W_CM - first_w) / max(1, n_cols - 1)
    lwidths = [Cm(first_w)] + [Cm(other_w)] * (n_cols - 1)

    set_merged_row0_skip: set[int] = set()
    if n_rows >= 2:
        c = 1
        while c + 1 < n_cols:
            if lclean[0][c].strip() and not lclean[0][c + 1].strip():
                tbl.rows[0].cells[c].merge(tbl.rows[0].cells[c + 1])
                set_merged_row0_skip.add(c + 1)
                c += 2
            else:
                c += 1

    for r_idx, row_vals in enumerate(lclean):
        row = tbl.rows[r_idx]
        trpr = row._tr.get_or_add_trPr()
        trpr.append(OxmlElement("w:cantSplit"))
        if r_idx < 2:
            trpr.append(OxmlElement("w:tblHeader"))
        lrow_cells = list(row.cells)
        for c_idx, val in enumerate(row_vals):
            if r_idx == 0 and c_idx in set_merged_row0_skip:
                continue
            cell = lrow_cells[c_idx]
            cell.width = lwidths[c_idx] * 2 if (r_idx == 0 and (c_idx + 1) in set_merged_row0_skip) else lwidths[c_idx]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            rlw.configure_paragraph(
                p,
                align=WD_ALIGN_PARAGRAPH.LEFT if (c_idx == 0 and r_idx >= 2) else WD_ALIGN_PARAGRAPH.CENTER,
                fixed_line_pt=None,
                space_before_pt=2.5,
                space_after_pt=2.5,
            )
            append_rich_ms_text(p, val, dict_omml, highlight_mode=highlight_mode, size_pt=10.5, base_bold=(r_idx < 2))
            top_b = ("single", 12, "000000") if r_idx == 0 else None
            bot_b = None
            if r_idx == 1:
                bot_b = ("single", 6, "000000")
            elif r_idx == n_rows - 1:
                bot_b = ("single", 12, "000000")
            set_cell_borders(cell, top=top_b, left=None, bottom=bot_b, right=None)


def append_figure_image(
    doc: Document,
    path_img: Path,
    page_break_before: bool = False,
    max_h_cm: float = 16.5,
    img_dpi: int = rlw.DEFAULT_IMG_DPI,
    img_codec: str = rlw.DEFAULT_IMG_CODEC,
    img_quality: int = rlw.DEFAULT_IMG_QUALITY,
) -> None:
    """Append centered inline image resampled to real print width x dpi (4:4:4 JPEG or lossless PNG)."""
    if not path_img.exists():
        rlw.fail(f"Referenced figure image not found: {path_img}")
    with Image.open(path_img) as im:
        w_px, h_px = im.size
    aspect = w_px / max(1, h_px)
    target_w = rlw.MAX_IMG_W_CM if aspect >= 1.15 else min(rlw.MAX_IMG_W_CM, max(10.0, max_h_cm * aspect))
    target_h = target_w / aspect
    if target_h > max_h_cm:
        target_h = max_h_cm
        target_w = target_h * aspect

    img_stream = rlw.prepare_image_stream(
        path_img, target_w_cm=target_w, img_dpi=img_dpi, img_codec=img_codec, img_quality=img_quality
    )

    para = doc.add_paragraph()
    rlw.configure_paragraph(
        para,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        fixed_line_pt=None,
        space_before_pt=4.0,
        space_after_pt=4.0,
        keep_with_next=True,
    )
    if page_break_before:
        para.paragraph_format.page_break_before = True
    run = para.add_run()
    run.add_picture(img_stream if isinstance(img_stream, io.BytesIO) else str(img_stream), width=Cm(target_w))


def build_manuscript_docx(
    path_md: Path,
    path_out: Path,
    highlight_mode: str = "yellow",
    fixed_line_pt: float = 21.0,
    img_dpi: int = rlw.DEFAULT_IMG_DPI,
    img_codec: str = rlw.DEFAULT_IMG_CODEC,
    img_quality: int = rlw.DEFAULT_IMG_QUALITY,
) -> dict[str, int]:
    """Build the complete manuscript .docx with AM-style page breaks and compact fixed line spacing."""
    lblock = parse_manuscript_md(path_md)
    lformula = collect_all_formulas(lblock)
    dict_omml = rlw.batch_convert_latex_to_omml(lformula)
    print(f"✅ Pandoc batch OMML converted: {len(dict_omml)} unique formula(s)")

    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(rlw.PAGE_W_CM)
    sec.page_height = Cm(rlw.PAGE_H_CM)
    sec.top_margin = Cm(rlw.MARGIN_TB_CM)
    sec.bottom_margin = Cm(rlw.MARGIN_TB_CM)
    sec.left_margin = Cm(rlw.MARGIN_LR_CM)
    sec.right_margin = Cm(rlw.MARGIN_LR_CM)

    configure_ms_styles(doc, fixed_line_pt=fixed_line_pt)
    rlw.ensure_math_settings(doc)
    rlw.add_page_number_footer(sec)

    set_h1_page_break = {"1. introduction", "table", "tables", "figures", "references"}

    n_figs = 0
    n_eqs = 0
    n_tables = 0
    seen_front_author = False
    prev_kind = ""

    for idx_blk, blk in enumerate(lblock):
        kind = blk["kind"]
        ctx = blk["ctx"]

        if kind == "title":
            p = doc.add_paragraph()
            rlw.configure_paragraph(
                p, align=WD_ALIGN_PARAGRAPH.CENTER, fixed_line_pt=None, space_before_pt=0.0, space_after_pt=6.0
            )
            append_rich_ms_text(p, blk["text"], dict_omml, highlight_mode=highlight_mode, size_pt=14.0, base_bold=True)

        elif kind == "h1":
            p = doc.add_paragraph(style="Heading 1")
            h_plain = re.sub(r"<[^>]+>", "", blk["text"]).strip().lower()
            if h_plain in set_h1_page_break:
                p.paragraph_format.page_break_before = True
                p.paragraph_format.space_before = Pt(0.0)
            elif h_plain in ("abstract", "keywords"):
                p.paragraph_format.space_before = Pt(6.0)
                p.paragraph_format.space_after = Pt(3.0)
            append_rich_ms_text(p, blk["text"], dict_omml, highlight_mode=highlight_mode, size_pt=14.0, base_bold=True)

        elif kind == "h2":
            p = doc.add_paragraph(style="Heading 2")
            append_rich_ms_text(p, blk["text"], dict_omml, highlight_mode=highlight_mode, size_pt=12.0, base_bold=True)

        elif kind == "h3":
            p = doc.add_paragraph(style="Heading 3")
            rlw.configure_paragraph(
                p, align=WD_ALIGN_PARAGRAPH.LEFT, fixed_line_pt=fixed_line_pt,
                space_before_pt=6.0, space_after_pt=2.0, keep_with_next=True,
            )
            append_rich_ms_text(
                p, blk["text"], dict_omml, highlight_mode=highlight_mode, size_pt=12.0, base_bold=True, base_italic=True
            )

        elif kind == "table_caption":
            p = doc.add_paragraph(style="Heading 3")
            rlw.configure_paragraph(
                p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, fixed_line_pt=fixed_line_pt,
                space_before_pt=4.0, space_after_pt=4.0, keep_with_next=True,
            )
            append_rich_ms_text(p, blk["text"], dict_omml, highlight_mode=highlight_mode, size_pt=12.0)

        elif kind == "fig_caption":
            p = doc.add_paragraph(style="Heading 3")
            rlw.configure_paragraph(
                p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, fixed_line_pt=fixed_line_pt,
                space_before_pt=0.0, space_after_pt=4.0, keep_together=True,
            )
            append_rich_ms_text(p, blk["text"], dict_omml, highlight_mode=highlight_mode, size_pt=12.0)

        elif kind == "image":
            path_img = (path_md.parent / blk["rel_path"]).resolve()
            next_cap_len = 0
            if idx_blk + 1 < len(lblock) and lblock[idx_blk + 1]["kind"] == "fig_caption":
                next_cap_len = len(re.sub(r"<[^>]+>", "", lblock[idx_blk + 1]["text"]))
            est_cap_cm = max(2.5, (next_cap_len / 85.0) * 0.78 + 1.0)
            extra_top_cm = 1.3 if n_figs == 0 else 0.0
            max_h_cm = max(11.0, min(16.8, 24.2 - est_cap_cm - extra_top_cm))
            append_figure_image(
                doc, path_img, page_break_before=(n_figs > 0), max_h_cm=max_h_cm,
                img_dpi=img_dpi, img_codec=img_codec, img_quality=img_quality,
            )
            n_figs += 1

        elif kind == "display_eq":
            append_numbered_display_eq(
                doc, blk["expr"], blk["tag"], blk["is_rev"], dict_omml, highlight_mode=highlight_mode
            )
            n_eqs += 1

        elif kind == "table":
            append_academic_table(doc, blk["rows"], dict_omml, highlight_mode=highlight_mode)
            n_tables += 1

        elif kind == "para":
            txt = blk["text"]
            p = doc.add_paragraph()
            if ctx == "front":
                # First front-matter paragraph after Title is treated as centered author list
                is_authors = (not seen_front_author) and (prev_kind == "title")
                if is_authors:
                    seen_front_author = True
                rlw.configure_paragraph(
                    p,
                    align=WD_ALIGN_PARAGRAPH.CENTER if is_authors else WD_ALIGN_PARAGRAPH.LEFT,
                    fixed_line_pt=None,
                    space_before_pt=0.0,
                    space_after_pt=3.0 if is_authors else 1.5,
                )
                append_rich_ms_text(
                    p, txt, dict_omml, highlight_mode=highlight_mode, size_pt=11.5 if is_authors else 10.0
                )
            elif ctx == "abstract":
                rlw.configure_paragraph(
                    p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, first_line_cm=0.0, fixed_line_pt=16.5
                )
                append_rich_ms_text(p, txt, dict_omml, highlight_mode=highlight_mode, size_pt=12.0)
            elif ctx == "keywords":
                rlw.configure_paragraph(p, align=WD_ALIGN_PARAGRAPH.LEFT, fixed_line_pt=16.5)
                append_rich_ms_text(p, txt, dict_omml, highlight_mode=highlight_mode, size_pt=12.0)
            elif ctx == "table":
                rlw.configure_paragraph(
                    p, align=WD_ALIGN_PARAGRAPH.LEFT, fixed_line_pt=17.0, space_before_pt=1.0, space_after_pt=1.0
                )
                append_rich_ms_text(p, txt, dict_omml, highlight_mode=highlight_mode, size_pt=10.5)
            elif ctx == "references":
                rlw.configure_paragraph(
                    p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, left_indent_cm=0.75, first_line_cm=-0.75,
                    fixed_line_pt=16.5, space_before_pt=0.0, space_after_pt=1.5,
                )
                append_rich_ms_text(p, txt, dict_omml, highlight_mode=highlight_mode, size_pt=10.5)
            else:
                no_indent = prev_kind == "display_eq" and txt.startswith("where ")
                rlw.configure_paragraph(
                    p,
                    align=WD_ALIGN_PARAGRAPH.JUSTIFY,
                    first_line_cm=0.0 if no_indent else rlw.FIRST_LINE_INDENT_CM,
                    fixed_line_pt=fixed_line_pt,
                )
                append_rich_ms_text(p, txt, dict_omml, highlight_mode=highlight_mode, size_pt=12.0)

        prev_kind = kind

    path_out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path_out))
    return {"blocks": len(lblock), "omml": len(dict_omml), "figs": n_figs, "eqs": n_eqs, "tables": n_tables}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Convert manuscript.md to AM-style Word (.docx).")
    parser.add_argument("-input", required=True, help="Path to source manuscript.md.")
    parser.add_argument("-output", required=True, help="Path to output .docx file.")
    parser.add_argument(
        "-highlight_mode",
        choices=["yellow", "blue", "none"],
        default="yellow",
        help="Revision highlight style: yellow (AM 2026 default), blue, or none.",
    )
    parser.add_argument("-line_spacing_pt", type=float, default=21.0, help="Exact line spacing in pt (default: 21.0).")
    parser.add_argument(
        "-img_dpi", type=int, default=rlw.DEFAULT_IMG_DPI,
        help=f"Resample embedded figures to real print width x dpi (0 = keep original; default: {rlw.DEFAULT_IMG_DPI}).",
    )
    parser.add_argument(
        "-img_codec", choices=["jpeg", "png"], default=rlw.DEFAULT_IMG_CODEC,
        help=f"Embedded figure codec: jpeg (4:4:4 subsampling=0) or png (lossless; default: {rlw.DEFAULT_IMG_CODEC}).",
    )
    parser.add_argument(
        "-img_quality", type=int, default=rlw.DEFAULT_IMG_QUALITY,
        help=f"JPEG quality when -img_codec jpeg (1-100; default: {rlw.DEFAULT_IMG_QUALITY}).",
    )
    return parser.parse_args()


def main() -> None:
    ### check
    args = parse_args()
    path_in = Path(args.input).resolve()
    path_out = Path(args.output).resolve()
    if not path_in.exists():
        rlw.fail(f"Input markdown not found: {path_in}")
    if args.line_spacing_pt <= 0:
        rlw.fail(f"-line_spacing_pt must be positive, got {args.line_spacing_pt}")
    if args.img_dpi < 0:
        rlw.fail(f"-img_dpi must be non-negative, got {args.img_dpi}")
    if not (1 <= args.img_quality <= 100):
        rlw.fail(f"-img_quality must be in [1, 100], got {args.img_quality}")
    ### to here

    ### main
    print(
        f"▶️ md2word_manuscript: {path_in.name} -> {path_out.name} "
        f"(highlight={args.highlight_mode}, line={args.line_spacing_pt}pt, "
        f"img={args.img_dpi}dpi/{args.img_codec}/q{args.img_quality})"
    )
    stats = build_manuscript_docx(
        path_md=path_in,
        path_out=path_out,
        highlight_mode=args.highlight_mode,
        fixed_line_pt=args.line_spacing_pt,
        img_dpi=args.img_dpi,
        img_codec=args.img_codec,
        img_quality=args.img_quality,
    )
    print(
        f"🎉 saved {path_out} | blocks={stats['blocks']}, unique_omml={stats['omml']}, "
        f"figs={stats['figs']}, display_eqs={stats['eqs']}, tables={stats['tables']}"
    )
    ### to here


if __name__ == "__main__":
    main()
