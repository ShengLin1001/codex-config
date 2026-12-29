#!/usr/bin/env python3
"""Convert a Markdown Response Letter into an AM-style publication Word (.docx) document.

Design rules:
    - Page setup matches Acta Materialia 2026 baseline: A4 portrait, 2.54 cm top/bottom,
      3.175 cm left/right (14.65 cm usable width), centered 9 pt Times New Roman page number footer.
    - All prose uses Times New Roman 12 pt (eastAsia SimSun), justified, with EXACT fixed line
      spacing (default 24.0 pt, matching AM 2026's 23.5–25 pt MathType layout) baked directly into
      Normal and Heading 1–3 styles so inline MathType/OMML equations never distort paragraph rhythm.
      Inline image paragraphs explicitly keep single/auto spacing so figures are never clipped.
    - 3-level Navigation Pane hierarchy (visually identical to AM 2026):
        Heading 1 (outlineLvl=0): Reviewer #N (12 pt TNR black bold underlined)
        Heading 2 (outlineLvl=1): Opening paragraph of each Question (12 pt TNR dark-blue italic)
        Heading 3 (outlineLvl=2): Every Figure caption and Table title (12 pt TNR black, bold title)
    - Math rendering pipeline (cross-platform + VisualTeX MathType OLE compatible):
        * Bare scalar numbers/units/plain upright indices (e.g. 7.2, -3.3%, 187.4 mJ/m^2, (111))
          stay in body Times New Roman with native <w:vertAlign> (NEVER <w:position> or Unicode ²).
        * All real math expressions ($...$ / $$...$$) are batch-converted via Pandoc texmath into
          schema-valid Word OMML (<m:oMath>) with upright descriptive subscripts (E_F -> E_{\\mathrm{F}}),
          explicit upright digit runs (<m:sty m:val="p"/>), and VisualTeX MathType MTEF fixes
          (preserve U+203E overbar, U+27C2 -> U+22A5 perp, peel trailing \\text{ \\AA} to TNR, U+2013 -> -,
          strip U+200B/U+2061/U+2062 zero-width chars, convert U+2001/U+2005 quad spaces to <m:nor/>).
    - Compact figure embedding: resamples inline figures to real print width x dpi (default 300 dpi)
      using 4:4:4 JPEG (subsampling=0, quality=85) or lossless PNG, keeping typical deliverables ~3 MB.
    - Clickable DOI/URL hyperlinks: supports Markdown [text](url), bare URLs, and optional
      -ref_links JSON mapping so parenthetical citations & Ref. [N] become native <w:hyperlink> links.
    - All inline images enforce keep_with_next=True so figures and captions never split across pages.

Functions:
    find_pandoc_binary: Locate system pandoc or bundled pypandoc_binary executable.
    batch_convert_latex_to_omml: Convert all unique LaTeX formulas in one Pandoc batch call.
    style_omml_element: Polish Pandoc <m:oMath> into schema-valid, MathType-safe Word OMML.
    inject_reference_links: Turn Ref. [N] and parenthetical citations into Markdown links via ref map.
    parse_markdown_rl: Parse structured Markdown Response Letter into title, reviewers, and Q/R items.
    truncate_closing_tail: Truncate red closing sentence after ", we" with "…" when requested.
    build_word_rl: Assemble the complete .docx document with optional cover skipping and partial responses.
"""

from __future__ import annotations

import argparse
import copy
import io
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image
Image.MAX_IMAGE_PIXELS = None
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from lxml import etree


# Layout constants calibrated to Acta Materialia 2026 Response Letter
PAGE_W_CM = 21.0
PAGE_H_CM = 29.7
MARGIN_TB_CM = 2.54
MARGIN_LR_CM = 3.175
USABLE_W_CM = PAGE_W_CM - 2.0 * MARGIN_LR_CM  # 14.65 cm
FIRST_LINE_INDENT_CM = 0.85  # ~480 twips (2 characters at 12 pt)
DEFAULT_FIXED_LINE_PT = 24.0  # Exact line spacing preventing uneven MathType/OMML row heights
MAX_IMG_W_CM = 14.5
MAX_IMG_H_CM = 18.8
DEFAULT_IMG_DPI = 300
DEFAULT_IMG_CODEC = "jpeg"
DEFAULT_IMG_QUALITY = 85

RGB_BLACK = RGBColor(0x00, 0x00, 0x00)
RGB_REVIEWER = RGBColor(0x2F, 0x54, 0x96)
RGB_RED_CLOSING = RGBColor(0xFF, 0x00, 0x00)
RGB_RED_DIFF = RGBColor(0xD9, 0x30, 0x25)
RGB_BLUE_QUOTE = RGBColor(0x00, 0x70, 0xC0)
RGB_HYPERLINK = RGBColor(0x00, 0x70, 0xC0)

MATH_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

# Unicode superscript/subscript map to strip if ever encountered in plain text
DICT_FORBIDDEN_UNI_SUBSUP = {
    "\u00b2": ("2", "sup"),
    "\u00b3": ("3", "sup"),
    "\u00b9": ("1", "sup"),
    "\u2070": ("0", "sup"),
    "\u2074": ("4", "sup"),
    "\u2075": ("5", "sup"),
    "\u2076": ("6", "sup"),
    "\u2077": ("7", "sup"),
    "\u2078": ("8", "sup"),
    "\u2079": ("9", "sup"),
    "\u207b": ("\u2212", "sup"),
    "\u207a": ("+", "sup"),
    "\u2080": ("0", "sub"),
    "\u2081": ("1", "sub"),
    "\u2082": ("2", "sub"),
    "\u2083": ("3", "sub"),
    "\u2084": ("4", "sub"),
    "\u2085": ("5", "sub"),
    "\u2086": ("6", "sub"),
    "\u2087": ("7", "sub"),
    "\u2088": ("8", "sub"),
    "\u2089": ("9", "sub"),
}

RE_INLINE_TOKEN = re.compile(
    r"(<br\s*/?>|"
    r"<a\s+href=\"(https?://[^\"]+)\">.*?</a>|"
    r"<span\s+style=\"color:(#[0-9A-Fa-f]{6}|[A-Za-z]+)\">|"
    r"</span>|"
    r"<u>|</u>|"
    r"<i>|</i>|"
    r"\*\*|"
    r"(?<!\*)\*(?!\*)|"
    r"\[[^\]\n]+\]\(https?://[^\s\)\n]+\)|"
    r"https?://[^\s\)\]\>,;]+|"
    r"(?<!\\)\$[^$\n]+(?<!\\)\$|"
    r"`[^`\n]+`)"
)

RE_INLINE_MATH = re.compile(r"(?<!\\)\$([^$\n]+?)(?<!\\)\$")
RE_DISPLAY_MATH = re.compile(r"^\$\$\s*(.+?)\s*\$\$$", flags=re.S)
RE_MD_LINK = re.compile(r"^\[([^\]]+)\]\((https?://[^\s\)]+)\)$")
RE_HTML_LINK = re.compile(r'^<a\s+href="(https?://[^"]+)">(.*?)</a>$')

# Pure scalar numbers/ranges/units/plain upright indices/acronyms that belong in body TNR (with native vertAlign),
# never as embedded equation boxes or MathType OLE objects.
RE_PURE_SCALAR = re.compile(
    r"^(?P<prefix>[+\-\u2212<>]|\\ge|\\geq|\\le|\\leq|\\sim)?\s*"
    r"(?P<num>\d+(?:\.\d+)?(?:\s*(?:\\text\{[\u2013\-]\}|[\u2013\-])\s*\d+(?:\.\d+)?)?)"
    r"(?P<suffix>"
    r"\\%|"
    r"\\times|"
    r"\^\\circ|"
    r"\\text\{\s*(?:\\AA|\u00c5|e/\\AA|e/\u00c5|nm|mm|px|Hz|N/m|meV/atom|eV|K|GPa|mJ/m)\s*\}(?:\^(?:\{-?\d+\}|-?\d+))?"
    r")?$"
)
RE_PLAIN_UPRIGHT_MATH = re.compile(
    r"^(?:[\(\[]\d{3,4}[\)\]]|\\mathrm\{[A-Za-z]+\}|\\text\{[A-Za-z]+\})$"
)
RE_TRAILING_ANGSTROM = re.compile(r"^(.*?)\\text\{\s*(?:\\AA|\u00c5)\s*\}$")
RE_TEX_COLOR_WRAP = re.compile(r"^\\(?:textcolor|color)\{([^}]+)\}\{(.+)\}$", flags=re.S)
RE_DIGITS_ONLY = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")

# Descriptive/proper-noun single-letter subscripts that must be upright per IUPAC/IUPAP physics typography
LIST_UPRIGHT_SUBSCRIPT_FIXES = [
    (re.compile(r"\bE_F\b"), r"E_{\\mathrm{F}}"),
    (re.compile(r"\bE_\{F\}"), r"E_{\\mathrm{F}}"),
    (re.compile(r"\bC_s\b"), r"C_{\\mathrm{s}}"),
    (re.compile(r"\bC_\{s\}"), r"C_{\\mathrm{s}}"),
]


# Shared scalar prefix map reused by sibling md2word_manuscript.py to prevent drift (e.g. \sim -> ~)
DICT_SCALAR_PREFIX = {
    "-": "\u2212",
    "\u2212": "\u2212",
    "+": "+",
    "<": "< ",
    ">": "> ",
    r"\ge": "\u2265 ",
    r"\geq": "\u2265 ",
    r"\le": "\u2264 ",
    r"\leq": "\u2264 ",
    r"\sim": "~",
}


def fail(msg: str) -> None:
    """Print standardized error message and abort."""
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def strip_math_color_wrapper(latex_expr: str) -> tuple[str, str | None]:
    """Peel outer \\color{...}{...} or \\textcolor{...}{...} wrappers (e.g. Obsidian red/blue math)."""
    s = latex_expr.strip()
    color_spec: str | None = None
    while True:
        m = RE_TEX_COLOR_WRAP.match(s)
        if not m:
            break
        if color_spec is None:
            color_spec = m.group(1).strip()
        s = m.group(2).strip()
    return s, color_spec


def resolve_tex_color(
    color_spec: str | None,
    fallback: RGBColor,
    keep_diff_red: bool = False,
    is_closing_line: bool = False,
) -> RGBColor:
    """Map a LaTeX color spec (#D93025, blue, etc.) to an RGBColor honoring keep_diff_red."""
    if not color_spec:
        return fallback
    low = color_spec.strip().lower()
    if low in ("#d93025", "red"):
        if is_closing_line:
            return RGB_RED_CLOSING
        return RGB_RED_DIFF if keep_diff_red else fallback
    if low == "#0b8043":
        if is_closing_line and not keep_diff_red:
            return RGB_RED_CLOSING
        if not keep_diff_red:
            return fallback
        return RGBColor(0x0B, 0x80, 0x43)
    if low in ("#0070c0", "blue"):
        return RGB_BLUE_QUOTE
    if low == "#2f5496":
        return RGB_REVIEWER
    if re.match(r"^#[0-9a-f]{6}$", low):
        return RGBColor(int(low[1:3], 16), int(low[3:5], 16), int(low[5:7], 16))
    return fallback


def is_plain_body_math(latex_expr: str) -> bool:
    """Return True if a $...$ span is a bare scalar/unit/plain upright index that should stay TNR text."""
    s = latex_expr.strip()
    return bool(RE_PURE_SCALAR.match(s) or RE_PLAIN_UPRIGHT_MATH.match(s))


def split_trailing_angstrom(latex_expr: str) -> tuple[str, str]:
    """Peel trailing `\\text{ \\AA}` out of inline math so MathType MTEF never turns Å into '?'."""
    s = latex_expr.strip()
    m = RE_TRAILING_ANGSTROM.match(s)
    if m and m.group(1).strip():
        return m.group(1).strip(), " \u00c5"
    return s, ""


def set_run_font(
    run,
    size_pt: float = 12.0,
    color: RGBColor = RGB_BLACK,
    bold: bool = False,
    italic: bool = False,
    underline: bool = False,
    vert_align: str | None = None,
    font_name: str = "Times New Roman",
) -> None:
    """Apply explicit Times New Roman + SimSun font properties and native vertAlign."""
    run.bold = bold
    run.italic = italic
    run.underline = underline
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.font.color.rgb = color
    if vert_align == "sup":
        run.font.superscript = True
    elif vert_align == "sub":
        run.font.subscript = True

    rpr = run._r.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), font_name)
    rfonts.set(qn("w:hAnsi"), font_name)
    rfonts.set(qn("w:cs"), font_name)
    rfonts.set(qn("w:eastAsia"), "宋体")


def _build_run_xml(
    text: str,
    size_pt: float = 12.0,
    color: RGBColor = RGB_BLACK,
    bold: bool = False,
    italic: bool = False,
    underline: bool = False,
    vert_align: str | None = None,
    font_name: str = "Times New Roman",
) -> OxmlElement:
    """Build a standalone schema-valid <w:r> element (used inside <w:hyperlink>)."""
    r_el = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    rfonts = OxmlElement("w:rFonts")
    rfonts.set(qn("w:ascii"), font_name)
    rfonts.set(qn("w:hAnsi"), font_name)
    rfonts.set(qn("w:cs"), font_name)
    rfonts.set(qn("w:eastAsia"), "宋体")
    rpr.append(rfonts)
    if bold:
        rpr.append(OxmlElement("w:b"))
    if italic:
        rpr.append(OxmlElement("w:i"))
    col = OxmlElement("w:color")
    col.set(qn("w:val"), str(color))
    rpr.append(col)
    sz_val = str(int(round(size_pt * 2)))
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), sz_val)
    rpr.append(sz)
    szcs = OxmlElement("w:szCs")
    szcs.set(qn("w:val"), sz_val)
    rpr.append(szcs)
    if underline:
        u_el = OxmlElement("w:u")
        u_el.set(qn("w:val"), "single")
        rpr.append(u_el)
    if vert_align == "sup":
        va = OxmlElement("w:vertAlign")
        va.set(qn("w:val"), "superscript")
        rpr.append(va)
    elif vert_align == "sub":
        va = OxmlElement("w:vertAlign")
        va.set(qn("w:val"), "subscript")
        rpr.append(va)
    r_el.append(rpr)
    t_el = OxmlElement("w:t")
    t_el.set(qn("xml:space"), "preserve")
    t_el.text = text
    r_el.append(t_el)
    return r_el


def emit_safe_text(
    para,
    text: str,
    color: RGBColor = RGB_BLACK,
    bold: bool = False,
    italic: bool = False,
    underline: bool = False,
    vert_align: str | None = None,
) -> None:
    """Emit text run(s), converting any stray Unicode sub/sup chars into native vertAlign."""
    if not text:
        return
    lbuf: list[str] = []
    for ch in text:
        if ch in DICT_FORBIDDEN_UNI_SUBSUP and vert_align is None:
            if lbuf:
                run = para.add_run("".join(lbuf))
                set_run_font(run, color=color, bold=bold, italic=italic, underline=underline)
                lbuf = []
            base_ch, va = DICT_FORBIDDEN_UNI_SUBSUP[ch]
            run = para.add_run(base_ch)
            set_run_font(run, color=color, bold=bold, italic=italic, underline=underline, vert_align=va)
        else:
            lbuf.append(ch)
    if lbuf:
        run = para.add_run("".join(lbuf))
        set_run_font(
            run,
            color=color,
            bold=bold,
            italic=italic,
            underline=underline,
            vert_align=vert_align,
        )


def emit_hyperlink(
    para,
    label_md: str,
    url: str,
    color: RGBColor = RGB_HYPERLINK,
    bold: bool = False,
    italic: bool = False,
    underline: bool = True,
) -> None:
    """Append a schema-valid external <w:hyperlink> preserving inline *italic*/*bold* inside the label."""
    rel_id = para.part.relate_to(url, RT.HYPERLINK, is_external=True)
    hl = OxmlElement("w:hyperlink")
    hl.set(f"{{{REL_NS}}}id", rel_id)
    hl.set(qn("w:history"), "1")

    cur_bold = bold
    cur_italic = italic
    re_style = re.compile(r"(\*\*|(?<!\*)\*(?!\*)|<i>|</i>)")
    pos = 0
    for m in re_style.finditer(label_md):
        if m.start() > pos:
            hl.append(
                _build_run_xml(
                    label_md[pos : m.start()],
                    color=color,
                    bold=cur_bold,
                    italic=cur_italic,
                    underline=underline,
                )
            )
        tok = m.group(0)
        pos = m.end()
        if tok == "**":
            cur_bold = not cur_bold
        elif tok == "*":
            cur_italic = not cur_italic
        elif tok == "<i>":
            cur_italic = True
        elif tok == "</i>":
            cur_italic = italic
    if pos < len(label_md):
        hl.append(
            _build_run_xml(
                label_md[pos:],
                color=color,
                bold=cur_bold,
                italic=cur_italic,
                underline=underline,
            )
        )
    para._p.append(hl)


def emit_plain_body_math(
    para,
    latex_expr: str,
    color: RGBColor = RGB_BLACK,
    bold: bool = False,
    italic: bool = False,
    underline: bool = False,
) -> None:
    """Render a bare scalar/unit/plain upright token in Times New Roman with native w:vertAlign."""
    s = latex_expr.strip()
    if RE_PLAIN_UPRIGHT_MATH.match(s):
        txt = re.sub(r"^\\(?:mathrm|text)\{(.*)\}$", r"\1", s)
        emit_safe_text(para, txt, color=color, bold=bold, italic=italic, underline=underline)
        return

    m = RE_PURE_SCALAR.match(s)
    if not m:
        fail(f"Unexpected plain scalar expression: ${s}$")
    prefix = m.group("prefix") or ""
    num = m.group("num") or ""
    suffix = m.group("suffix") or ""

    p_txt = DICT_SCALAR_PREFIX.get(prefix, prefix)
    num_txt = re.sub(r"\s*\\text\{([\u2013\-])\}\s*", r"\1", num)
    emit_safe_text(para, p_txt + num_txt, color=color, bold=bold, italic=italic, underline=underline)

    if not suffix:
        return
    if suffix == r"\%":
        emit_safe_text(para, "%", color=color, bold=bold, italic=italic, underline=underline)
    elif suffix == r"\times":
        emit_safe_text(para, "\u00d7", color=color, bold=bold, italic=italic, underline=underline)
    elif suffix == r"^\circ":
        emit_safe_text(para, "\u00b0", color=color, bold=bold, italic=italic, underline=underline)
    else:
        m_u = re.match(r"^\\text\{(.*?)\}(?:\^(?:\{(-?\d+)\}|(-?\d+)))?$", suffix)
        if not m_u:
            fail(f"Cannot parse unit suffix in ${s}$")
        unit_txt = m_u.group(1).replace(r"\AA", "\u00c5")
        exp_txt = m_u.group(2) or m_u.group(3)
        emit_safe_text(para, unit_txt, color=color, bold=bold, italic=italic, underline=underline)
        if exp_txt:
            exp_clean = exp_txt.replace("-", "\u2212")
            emit_safe_text(
                para,
                exp_clean,
                color=color,
                bold=bold,
                italic=italic,
                underline=underline,
                vert_align="sup",
            )


def configure_paragraph(
    para,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.JUSTIFY,
    first_line_cm: float = 0.0,
    left_indent_cm: float = 0.0,
    fixed_line_pt: float | None = DEFAULT_FIXED_LINE_PT,
    space_before_pt: float = 0.0,
    space_after_pt: float = 0.0,
    keep_with_next: bool = False,
    keep_together: bool = False,
) -> None:
    """Set consistent AM-style paragraph formatting with fixed exact line spacing (or single for images)."""
    pf = para.paragraph_format
    pf.alignment = align
    pf.first_line_indent = Cm(first_line_cm) if first_line_cm else Cm(0.0)
    pf.left_indent = Cm(left_indent_cm) if left_indent_cm else Cm(0.0)
    if fixed_line_pt is not None:
        pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        pf.line_spacing = Pt(fixed_line_pt)
    else:
        # Image paragraphs MUST use auto/single spacing so Word never clips images to line height
        pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
        pf.line_spacing = 1.0
    pf.space_before = Pt(space_before_pt)
    pf.space_after = Pt(space_after_pt)
    pf.keep_with_next = keep_with_next
    pf.keep_together = keep_together


def configure_base_styles(doc: Document, fixed_line_pt: float = DEFAULT_FIXED_LINE_PT) -> None:
    """Configure docDefaults, Normal, Heading 1 (Reviewer), Heading 2 (Question), Heading 3 (Fig/Table)."""

    def _reset_style_rpr(
        style,
        color: RGBColor,
        bold: bool,
        italic: bool,
        underline: bool,
    ) -> None:
        style.font.name = "Times New Roman"
        style.font.size = Pt(12.0)
        style.font.color.rgb = color
        style.font.bold = bold
        style.font.italic = italic
        style.font.underline = underline
        rpr = style.element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.insert(0, rfonts)
        # Strip Word theme-font attributes so Heading styles never fall back to Calibri/Cambria Light
        for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            qattr = qn(f"w:{attr}")
            if qattr in rfonts.attrib:
                del rfonts.attrib[qattr]
        rfonts.set(qn("w:ascii"), "Times New Roman")
        rfonts.set(qn("w:hAnsi"), "Times New Roman")
        rfonts.set(qn("w:cs"), "Times New Roman")
        rfonts.set(qn("w:eastAsia"), "宋体")
        col = rpr.find(qn("w:color"))
        if col is not None:
            for attr in ("themeColor", "themeTint", "themeShade"):
                qattr = qn(f"w:{attr}")
                if qattr in col.attrib:
                    del col.attrib[qattr]

    def _set_style_exact_spacing(style, align: WD_ALIGN_PARAGRAPH, space_after_pt: float = 0.0) -> None:
        pf = style.paragraph_format
        pf.alignment = align
        pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        pf.line_spacing = Pt(fixed_line_pt)
        pf.space_before = Pt(0)
        pf.space_after = Pt(space_after_pt)

    # Also bake exact line spacing and TNR 12 pt into w:docDefaults so newly typed paragraphs inherit it
    styles_el = doc.styles.element
    dd = styles_el.find(qn("w:docDefaults"))
    if dd is not None:
        ppr_def = dd.find(f"{qn('w:pPrDefault')}/{qn('w:pPr')}")
        if ppr_def is not None:
            sp_def = ppr_def.find(qn("w:spacing"))
            if sp_def is None:
                sp_def = OxmlElement("w:spacing")
                ppr_def.append(sp_def)
            sp_def.set(qn("w:before"), "0")
            sp_def.set(qn("w:after"), "0")
            sp_def.set(qn("w:line"), str(int(round(fixed_line_pt * 20))))
            sp_def.set(qn("w:lineRule"), "exact")

    # Normal style
    st_norm = doc.styles["Normal"]
    _reset_style_rpr(st_norm, color=RGB_BLACK, bold=False, italic=False, underline=False)
    _set_style_exact_spacing(st_norm, align=WD_ALIGN_PARAGRAPH.JUSTIFY)

    # Heading 1 -> Reviewer #N (outlineLvl=0, 12 pt TNR black bold underlined)
    st_h1 = doc.styles["Heading 1"]
    _reset_style_rpr(st_h1, color=RGB_BLACK, bold=True, italic=False, underline=True)
    _set_style_exact_spacing(st_h1, align=WD_ALIGN_PARAGRAPH.LEFT)
    st_h1.paragraph_format.keep_with_next = True

    # Heading 2 -> Question prompt opening paragraph (outlineLvl=1, 12 pt TNR dark-blue italic)
    st_h2 = doc.styles["Heading 2"]
    _reset_style_rpr(st_h2, color=RGB_REVIEWER, bold=False, italic=True, underline=False)
    _set_style_exact_spacing(st_h2, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
    st_h2.paragraph_format.keep_with_next = True

    # Heading 3 -> Figure captions & Table titles (outlineLvl=2, 12 pt TNR black, visually identical to Normal caption)
    st_h3 = doc.styles["Heading 3"]
    _reset_style_rpr(st_h3, color=RGB_BLACK, bold=False, italic=False, underline=False)
    _set_style_exact_spacing(st_h3, align=WD_ALIGN_PARAGRAPH.JUSTIFY, space_after_pt=6.0)
    st_h3.paragraph_format.keep_with_next = False
    st_h3.paragraph_format.keep_together = True


def ensure_math_settings(doc: Document) -> None:
    """Attach standard Cambria Math <m:mathPr> to word/settings.xml for identical Win/Mac rendering."""
    settings_el = doc.settings.element
    if settings_el.find(f"{{{MATH_NS}}}mathPr") is not None:
        return
    math_pr = parse_xml(
        f'<m:mathPr {nsdecls("m")}>'
        f'  <m:mathFont m:val="Cambria Math"/>'
        f'  <m:brkBin m:val="before"/>'
        f'  <m:brkBinSub m:val="--"/>'
        f'  <m:smallFrac m:val="0"/>'
        f'  <m:dispDef/>'
        f'  <m:lMargin m:val="0"/>'
        f'  <m:rMargin m:val="0"/>'
        f'  <m:defJc m:val="centerGroup"/>'
        f'  <m:wrapIndent m:val="1440"/>'
        f'  <m:intLim m:val="subSup"/>'
        f'  <m:naryLim m:val="undOvr"/>'
        f"</m:mathPr>"
    )
    settings_el.append(math_pr)


def add_left_accent_border(para, hex_color: str = "0070C0") -> None:
    """Add a subtle left vertical border in schema-valid <w:pPr> order (before spacing/ind/jc)."""
    ppr = para._p.get_or_add_pPr()
    pbdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'  <w:left w:val="single" w:sz="12" w:space="8" w:color="{hex_color}"/>'
        f"</w:pBdr>"
    )
    set_pre_tags = {
        qn("w:pStyle"),
        qn("w:keepNext"),
        qn("w:keepLines"),
        qn("w:pageBreakBefore"),
        qn("w:framePr"),
        qn("w:widowControl"),
        qn("w:numPr"),
        qn("w:suppressLineNumbers"),
    }
    insert_idx = 0
    for idx, child in enumerate(list(ppr)):
        if child.tag in set_pre_tags:
            insert_idx = idx + 1
        else:
            break
    ppr.insert(insert_idx, pbdr)


def add_page_number_footer(section) -> None:
    """Add centered 9 pt Times New Roman PAGE field in the default footer."""
    footer = section.footer
    footer.is_linked_to_previous = False
    para = footer.paragraphs[0]
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.paragraph_format.space_before = Pt(0)
    para.paragraph_format.space_after = Pt(0)
    para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
    para.paragraph_format.line_spacing = 1.0

    run_begin = para.add_run()
    set_run_font(run_begin, size_pt=9.0)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    run_begin._r.append(fld_begin)

    run_instr = para.add_run()
    set_run_font(run_instr, size_pt=9.0)
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE \\* MERGEFORMAT "
    run_instr._r.append(instr)

    run_sep = para.add_run()
    set_run_font(run_sep, size_pt=9.0)
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    run_sep._r.append(fld_sep)

    run_val = para.add_run("1")
    set_run_font(run_val, size_pt=9.0)

    run_end = para.add_run()
    set_run_font(run_end, size_pt=9.0)
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run_end._r.append(fld_end)


# ---------------------------------------------------------------------------
# Reference DOI hyperlink injector (non-destructive, keeps source .md untouched)
# ---------------------------------------------------------------------------


def load_ref_links(path_ref_links: Path | None) -> dict[str, Any]:
    """Load optional JSON map of numbered Ref. [N] DOIs and exact citation-text DOIs."""
    if path_ref_links is None:
        return {"ref_numbers": {}, "citations": {}}
    if not path_ref_links.exists():
        fail(f"Reference links JSON not found: {path_ref_links}")
    data = json.loads(path_ref_links.read_text(encoding="utf-8"))
    return {
        "ref_numbers": {str(k): str(v) for k, v in data.get("ref_numbers", {}).items()},
        "citations": {str(k): str(v) for k, v in data.get("citations", {}).items()},
    }


def inject_reference_links(text: str, dict_ref_links: dict[str, Any]) -> str:
    """Wrap matching citation phrases and Ref. [N] / Refs. [N, M] numbers in HTML anchor tags."""
    dict_cites = dict_ref_links.get("citations", {})
    dict_nums = dict_ref_links.get("ref_numbers", {})
    if not dict_cites and not dict_nums:
        return text

    out = text
    # 1. Exact citation strings (longest first); use <a href="..."> so inner brackets never collide
    for cite_str in sorted(dict_cites.keys(), key=len, reverse=True):
        url = dict_cites[cite_str]
        anchor = f'<a href="{url}">{cite_str}</a>'
        if cite_str in out and anchor not in out:
            out = out.replace(cite_str, anchor)

    # 2. Numbered Ref. [14] / Refs. [16, 41] -> link Ref. [14] or each mapped number cleanly
    if dict_nums:
        def _repl_refs(m: re.Match) -> str:
            prefix = m.group(1)  # "Ref. " or "Refs. "
            inner = m.group(2)   # e.g. "14" or "16, 41"
            lparts = [p.strip() for p in inner.split(",")]
            if len(lparts) == 1 and lparts[0] in dict_nums:
                return f'<a href="{dict_nums[lparts[0]]}">{prefix}[{lparts[0]}]</a>'
            llinked = [f'<a href="{dict_nums[p]}">{p}</a>' if p in dict_nums else p for p in lparts]
            return f"{prefix}[" + ", ".join(llinked) + "]"

        out = re.sub(r"(?<!>)(Refs?\.\s*)\[(\d+(?:\s*,\s*\d+)*)\]", _repl_refs, out)

    return out


# ---------------------------------------------------------------------------
# Pandoc LaTeX -> Word OMML batch converter (uniform + VisualTeX MathType-safe)
# ---------------------------------------------------------------------------


def find_pandoc_binary() -> str:
    """Locate system pandoc or bundled pypandoc_binary executable."""
    sys_pandoc = shutil.which("pandoc")
    if sys_pandoc:
        return sys_pandoc
    try:
        import pypandoc

        path_bin = pypandoc.get_pandoc_path()
        if path_bin:
            if Path(path_bin).exists():
                return path_bin
            if Path(path_bin + ".exe").exists():
                return path_bin + ".exe"
    except Exception:
        pass
    fail(
        "Pandoc binary not found. Install pandoc (e.g. `brew install pandoc` on macOS) "
        "or `pip install pypandoc-binary` in your Python environment."
    )
    return ""


def _extract_braced(s: str, idx: int) -> tuple[str, int] | None:
    """Extract balanced {...} group starting at idx, returning (inner, next_idx)."""
    n = len(s)
    while idx < n and s[idx].isspace():
        idx += 1
    if idx >= n or s[idx] != "{":
        return None
    depth = 0
    start = idx + 1
    pos = idx
    while pos < n:
        if s[pos] == "{" and (pos == 0 or s[pos - 1] != "\\"):
            depth += 1
        elif s[pos] == "}" and (pos == 0 or s[pos - 1] != "\\"):
            depth -= 1
            if depth == 0:
                return s[start:pos], pos + 1
        pos += 1
    return None


def _needs_num_parens(expr: str) -> bool:
    """Return True if numerator has top-level binary +, -, or / that needs parentheses before '/'."""
    depth = 0
    for idx, ch in enumerate(expr):
        if ch in "{([":
            depth += 1
        elif ch in "})]":
            depth = max(0, depth - 1)
        elif depth == 0 and (ch == "/" or (ch in "+-\u2212" and idx > 0)):
            return True
    return False


def _is_simple_denom(expr: str) -> bool:
    """Return True if denominator is a single atomic token that needs no parentheses after '/'."""
    s = expr.strip()
    return bool(re.match(r"^(?:\d+(?:\.\d+)?|[A-Za-z](?:_[A-Za-z0-9\{\}\\,]+)?|\\[A-Za-z]+)$", s))


def flatten_inline_fractions(latex_expr: str) -> str:
    """Convert inline stacked \\frac{num}{den} into linear slash num/den so exact line spacing never clips."""
    re_frac = re.compile(r"\\(?:d|t)?frac(?![A-Za-z])")
    s = latex_expr
    while True:
        m = re_frac.search(s)
        if not m:
            break
        num_res = _extract_braced(s, m.end())
        if num_res is None:
            break
        num_raw, pos1 = num_res
        den_res = _extract_braced(s, pos1)
        if den_res is None:
            break
        den_raw, pos2 = den_res
        num = flatten_inline_fractions(num_raw.strip())
        den = flatten_inline_fractions(den_raw.strip())
        num_out = f"({num})" if _needs_num_parens(num) else num
        den_out = den if _is_simple_denom(den) else f"({den})"
        prefix = s[: m.start()]
        # Avoid fusing a preceding TeX command like \Delta\frac{a}{b} into \Deltaa/b
        sep = " " if re.search(r"\\[A-Za-z]+$", prefix) and num_out and num_out[0].isalpha() else ""
        s = prefix + sep + f"{num_out}/{den_out}" + s[pos2:]
    return s


def normalize_latex_for_pandoc(latex_expr: str, is_display: bool = False) -> str:
    """Normalize LaTeX macros for Pandoc consistency, upright physics subscripts, and MathType MTEF."""
    s = re.sub(r"\s+", " ", latex_expr.strip())
    # 1. Enforce upright descriptive subscripts (E_F -> E_{\mathrm{F}}, C_s -> C_{\mathrm{s}})
    for pat, repl in LIST_UPRIGHT_SUBSCRIPT_FIXES:
        s = pat.sub(repl, s)
    # 2. Inline math avoids tall stacked \frac{}{} which clips under fixed exact line spacing
    if not is_display:
        s = flatten_inline_fractions(s)
    # 3. Replace text-mode \AA with UTF-8 Å so every Pandoc version (2.x/3.x) renders it cleanly
    s = re.sub(r"\\AA(?![A-Za-z])", "\u00c5", s)
    # 4. Replace Unicode en-dash (U+2013) inside math with ASCII hyphen so MathType MTEF never emits '?'
    s = s.replace("\u2013", "-")
    return s


def batch_convert_latex_to_omml(lformula: list[tuple[str, bool]]) -> dict[tuple[str, bool], etree._Element]:
    """Convert all unique (latex_expr, is_display) formulas into Word OMML <m:oMath> in one Pandoc call.

    Args:
        lformula: List of (raw LaTeX without outer $, is_display) tuples.

    Returns:
        Mapping from (raw LaTeX string, is_display) to raw lxml <m:oMath> element.
    """
    lunique: list[tuple[str, bool]] = []
    set_seen: set[tuple[str, bool]] = set()
    for expr, is_disp in lformula:
        key = (expr.strip(), bool(is_disp))
        if key[0] and key not in set_seen:
            set_seen.add(key)
            lunique.append(key)

    if not lunique:
        return {}

    pandoc_bin = find_pandoc_binary()
    lmd_lines = [
        f"EQ{idx:05d} ${normalize_latex_for_pandoc(expr, is_display=is_disp)}$"
        for idx, (expr, is_disp) in enumerate(lunique)
    ]
    md_payload = "\n\n".join(lmd_lines)

    with tempfile.TemporaryDirectory(prefix="p_md2word_") as tmp_dir:
        path_tmp_docx = Path(tmp_dir) / "batch_eq.docx"
        proc = subprocess.run(
            [pandoc_bin, "-f", "markdown+tex_math_dollars", "-t", "docx", "-o", str(path_tmp_docx)],
            input=md_payload.encode("utf-8"),
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0 or not path_tmp_docx.exists():
            err_msg = proc.stderr.decode("utf-8", errors="ignore").strip()
            fail(f"Pandoc LaTeX->OMML batch conversion failed (rc={proc.returncode}): {err_msg}")

        with zipfile.ZipFile(path_tmp_docx, "r") as zf:
            root = etree.fromstring(zf.read("word/document.xml"))

    dict_omml: dict[tuple[str, bool], etree._Element] = {}
    for p_el in root.findall(f".//{{{WORD_NS}}}body/{{{WORD_NS}}}p"):
        txt = "".join(t.text or "" for t in p_el.findall(f".//{{{WORD_NS}}}t")).strip()
        m_id = re.match(r"^EQ(\d{5})$", txt)
        if not m_id:
            continue
        idx = int(m_id.group(1))
        om_el = p_el.find(f"{{{MATH_NS}}}oMath")
        if om_el is not None:
            dict_omml[lunique[idx]] = om_el

    lmissing = [key for key in lunique if key not in dict_omml]
    if lmissing:
        fail(f"Pandoc failed to produce OMML for {len(lmissing)} formula(s): {lmissing[:5]}")
    return dict_omml


def _make_omml_wrpr(
    color_hex: str,
    size_half_pt: str = "24",
    bold: bool = False,
    underline: bool = False,
) -> etree._Element:
    """Build schema-valid <w:rPr> for Cambria Math runs and <m:ctrlPr>."""
    wrpr = etree.Element(f"{{{WORD_NS}}}rPr")
    rf = etree.SubElement(wrpr, f"{{{WORD_NS}}}rFonts")
    rf.set(f"{{{WORD_NS}}}ascii", "Cambria Math")
    rf.set(f"{{{WORD_NS}}}hAnsi", "Cambria Math")
    rf.set(f"{{{WORD_NS}}}cs", "Cambria Math")
    if bold:
        etree.SubElement(wrpr, f"{{{WORD_NS}}}b")
    col = etree.SubElement(wrpr, f"{{{WORD_NS}}}color")
    col.set(f"{{{WORD_NS}}}val", color_hex)
    sz = etree.SubElement(wrpr, f"{{{WORD_NS}}}sz")
    sz.set(f"{{{WORD_NS}}}val", size_half_pt)
    szcs = etree.SubElement(wrpr, f"{{{WORD_NS}}}szCs")
    szcs.set(f"{{{WORD_NS}}}val", size_half_pt)
    if underline:
        u_el = etree.SubElement(wrpr, f"{{{WORD_NS}}}u")
        u_el.set(f"{{{WORD_NS}}}val", "single")
    return wrpr


def style_omml_element(
    om_raw: etree._Element,
    latex_expr: str,
    color: RGBColor = RGB_BLACK,
    underline: bool = False,
    size_pt: float = 12.0,
) -> etree._Element:
    """Deep-copy and polish a Pandoc <m:oMath> into schema-valid, VisualTeX MathType-safe OMML.

    Note: Outer paragraph bold (e.g. bold Figure caption title) is intentionally NOT injected into
    math <w:rPr> because LaTeX \\mathbf already sets <m:sty m:val="b"/>, whereas injecting <w:b/>
    onto digit runs caused VisualTeX's OMML->MathType converter to turn 30°/90° slanted italic.
    """
    om = copy.deepcopy(om_raw)
    color_hex = str(color)
    size_half_pt = str(int(round(size_pt * 2)))

    # 1. Keep Pandoc's U+203E overline on <m:accPr><m:chr> (VisualTeX MathType MTEF maps U+203E/U+00AF
    #    to native TemplateOverbar, whereas U+0304 turns into a missing-glyph replacement diamond).
    #    Map Pandoc's U+27C2 (⟂) to standard U+22A5 (⊥) recognized by MathType's Symbol font.
    #    Strip MTEF-unsafe zero-width chars (e.g. U+200B emitted by Pandoc for \!) that turn into
    #    black-diamond '?' in MathType, and convert U+2001/U+2005 quad spaces into <m:nor/> text spaces.
    xml_space_attr = "{http://www.w3.org/XML/1998/namespace}space"
    for mr in list(om.findall(f".//{{{MATH_NS}}}r")):
        mt = mr.find(f"{{{MATH_NS}}}t")
        if mt is None or not mt.text:
            continue
        cleaned = mt.text.replace("\u27c2", "\u22a5").replace("\u200b", "").replace("\u2061", "").replace("\u2062", "")
        if cleaned == "":
            parent = mr.getparent()
            # Keep parent container non-empty (e.g. <m:e>/<m:sub>) so OOXML schema never breaks
            if parent is not None and len(parent) > 1:
                parent.remove(mr)
            else:
                mt.text = ""
            continue
        if "\u2001" in cleaned or "\u2005" in cleaned:
            cleaned = cleaned.replace("\u2001", "  ").replace("\u2005", " ")
            mrpr = mr.find(f"{{{MATH_NS}}}rPr")
            if mrpr is None:
                mrpr = etree.Element(f"{{{MATH_NS}}}rPr")
                mr.insert(0, mrpr)
            if mrpr.find(f"{{{MATH_NS}}}nor") is None:
                mrpr.insert(0, etree.Element(f"{{{MATH_NS}}}nor"))
            sty_old = mrpr.find(f"{{{MATH_NS}}}sty")
            if sty_old is not None:
                mrpr.remove(sty_old)
            mt.set(xml_space_attr, "preserve")
        mt.text = cleaned

    # 2. Fix Pandoc's <m:nor/>+<m:sty/> schema conflict, restore upright bold for \mathbf{},
    #    and explicitly mark pure-digit runs upright (<m:sty m:val="p"/>) so digits never italicize.
    use_upright_bf = (r"\mathbf" in latex_expr) and (r"\boldsymbol" not in latex_expr) and (r"\bm" not in latex_expr)
    for mr in om.findall(f".//{{{MATH_NS}}}r"):
        mrpr = mr.find(f"{{{MATH_NS}}}rPr")
        mt_el = mr.find(f"{{{MATH_NS}}}t")
        txt_val = (mt_el.text or "").strip() if mt_el is not None else ""
        if mrpr is not None:
            has_nor = mrpr.find(f"{{{MATH_NS}}}nor") is not None
            sty = mrpr.find(f"{{{MATH_NS}}}sty")
            if has_nor and sty is not None:
                # OOXML CT_RPR forbids <m:sty> when <m:nor/> (normal text) is set
                mrpr.remove(sty)
            elif use_upright_bf and sty is not None and sty.get(f"{{{MATH_NS}}}val") == "bi":
                sty.set(f"{{{MATH_NS}}}val", "b")
            elif (not has_nor) and sty is None and RE_DIGITS_ONLY.match(txt_val):
                sty_new = etree.SubElement(mrpr, f"{{{MATH_NS}}}sty")
                sty_new.set(f"{{{MATH_NS}}}val", "p")
        elif RE_DIGITS_ONLY.match(txt_val):
            mrpr = etree.Element(f"{{{MATH_NS}}}rPr")
            sty_new = etree.SubElement(mrpr, f"{{{MATH_NS}}}sty")
            sty_new.set(f"{{{MATH_NS}}}val", "p")
            mr.insert(0, mrpr)

        old_wrpr = mr.find(f"{{{WORD_NS}}}rPr")
        if old_wrpr is not None:
            mr.remove(old_wrpr)
        wrpr = _make_omml_wrpr(color_hex=color_hex, size_half_pt=size_half_pt, bold=False, underline=underline)
        mr.insert(1 if mrpr is not None else 0, wrpr)

    # 2b. Fix Pandoc matrix <m:mcPr> (CT_MCPr) XSD order: <m:count> must precede <m:mcJc>
    tag_mc_count = f"{{{MATH_NS}}}count"
    tag_mc_jc = f"{{{MATH_NS}}}mcJc"
    for mcpr in om.findall(f".//{{{MATH_NS}}}mcPr"):
        lchildren = list(mcpr)
        lcounts = [el for el in lchildren if el.tag == tag_mc_count]
        ljcs = [el for el in lchildren if el.tag == tag_mc_jc]
        lothers = [el for el in lchildren if el.tag not in (tag_mc_count, tag_mc_jc)]
        lordered = lcounts + ljcs + lothers
        if lordered != lchildren:
            for el in lchildren:
                mcpr.remove(el)
            for el in lordered:
                mcpr.append(el)

    # 3. Attach <m:ctrlPr> to math construct properties so fraction bars, overbars, and radicals inherit color/size
    for pr_tag in ("accPr", "fPr", "sSubPr", "sSupPr", "sSubSupPr", "radPr", "dPr", "barPr"):
        for pr_el in om.findall(f".//{{{MATH_NS}}}{pr_tag}"):
            if pr_el.find(f"{{{MATH_NS}}}ctrlPr") is None:
                ctrl = etree.SubElement(pr_el, f"{{{MATH_NS}}}ctrlPr")
                ctrl.append(
                    _make_omml_wrpr(color_hex=color_hex, size_half_pt=size_half_pt, bold=False, underline=underline)
                )
    return om


def append_math_to_paragraph(
    para,
    latex_expr: str,
    dict_omml: dict[tuple[str, bool], etree._Element],
    color: RGBColor = RGB_BLACK,
    underline: bool = False,
) -> None:
    """Append a Pandoc-converted, styled Word OMML <m:oMath> inline to a paragraph."""
    key = (latex_expr.strip(), False)
    if key not in dict_omml:
        fail(f"Formula missing from batch OMML cache: ${key[0]}$")
    om = style_omml_element(dict_omml[key], latex_expr=key[0], color=color, underline=underline)
    para._p.append(om)


def append_display_equation(
    doc: Document,
    latex_expr: str,
    dict_omml: dict[tuple[str, bool], etree._Element],
    color: RGBColor = RGB_BLACK,
    keep_diff_red: bool = False,
) -> None:
    """Append a centered display equation (<m:oMathPara>) with SINGLE line spacing so tall stacks never clip."""
    expr_clean, col_spec = strip_math_color_wrapper(latex_expr)
    eq_col = resolve_tex_color(col_spec, fallback=color, keep_diff_red=keep_diff_red)
    key = (expr_clean.strip(), True)
    if key not in dict_omml:
        fail(f"Display formula missing from batch OMML cache: $${key[0]}$$")
    para = doc.add_paragraph()
    configure_paragraph(
        para,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        fixed_line_pt=None,  # CRITICAL: standalone display equations use single/auto spacing to avoid clipping
        space_before_pt=6.0,
        space_after_pt=6.0,
    )
    om_para = etree.Element(f"{{{MATH_NS}}}oMathPara")
    om = style_omml_element(dict_omml[key], latex_expr=key[0], color=eq_col, underline=False)
    om_para.append(om)
    para._p.append(om_para)


# ---------------------------------------------------------------------------
# Inline Markdown / HTML rich-text parser
# ---------------------------------------------------------------------------


def append_rich_text(
    para,
    text: str,
    dict_omml: dict[tuple[str, bool], etree._Element],
    base_color: RGBColor = RGB_BLACK,
    base_bold: bool = False,
    base_italic: bool = False,
    base_underline: bool = False,
    keep_diff_red: bool = False,
    is_closing_line: bool = False,
) -> None:
    """Parse inline HTML spans, bold/italic/underline, Markdown/bare links, backticks, and $...$ math."""
    lcolor_stack = [base_color]
    bold = base_bold
    italic = base_italic
    underline = base_underline

    pos = 0
    for match in RE_INLINE_TOKEN.finditer(text):
        if match.start() > pos:
            emit_safe_text(
                para,
                text[pos : match.start()],
                color=lcolor_stack[-1],
                bold=bold,
                italic=italic,
                underline=underline,
            )
        tok = match.group(0)
        pos = match.end()

        if tok.startswith("<br"):
            run = para.add_run()
            set_run_font(run, color=lcolor_stack[-1], bold=bold, italic=italic, underline=underline)
            run.add_break()
        elif tok.startswith("<a "):
            m_hl = RE_HTML_LINK.match(tok)
            if m_hl:
                emit_hyperlink(
                    para,
                    label_md=m_hl.group(2),
                    url=m_hl.group(1),
                    color=RGB_HYPERLINK,
                    bold=bold,
                    italic=italic,
                    underline=True,
                )
        elif tok.startswith("<span"):
            lcolor_stack.append(
                resolve_tex_color(
                    match.group(3),
                    fallback=lcolor_stack[-1],
                    keep_diff_red=keep_diff_red,
                    is_closing_line=is_closing_line,
                )
            )
        elif tok == "</span>":
            if len(lcolor_stack) > 1:
                lcolor_stack.pop()
        elif tok == "<u>":
            underline = True
        elif tok == "</u>":
            underline = base_underline
        elif tok == "<i>":
            italic = True
        elif tok == "</i>":
            italic = base_italic
        elif tok == "**":
            bold = not bold
        elif tok == "*":
            italic = not italic
        elif RE_MD_LINK.match(tok):
            m_lk = RE_MD_LINK.match(tok)
            emit_hyperlink(
                para,
                label_md=m_lk.group(1),
                url=m_lk.group(2),
                color=RGB_HYPERLINK,
                bold=bold,
                italic=italic,
                underline=True,
            )
        elif tok.startswith("http://") or tok.startswith("https://"):
            url_clean = tok.rstrip(".,;)")
            trail = tok[len(url_clean) :]
            emit_hyperlink(para, label_md=url_clean, url=url_clean, color=RGB_HYPERLINK, bold=bold, italic=italic, underline=True)
            if trail:
                emit_safe_text(para, trail, color=lcolor_stack[-1], bold=bold, italic=italic, underline=underline)
        elif tok.startswith("$") and tok.endswith("$"):
            inner_clean, col_spec = strip_math_color_wrapper(tok[1:-1])
            math_col = resolve_tex_color(
                col_spec,
                fallback=lcolor_stack[-1],
                keep_diff_red=keep_diff_red,
                is_closing_line=is_closing_line,
            )
            if is_plain_body_math(inner_clean):
                emit_plain_body_math(
                    para,
                    inner_clean,
                    color=math_col,
                    bold=bold,
                    italic=italic,
                    underline=underline,
                )
            else:
                math_part, tail_unit = split_trailing_angstrom(inner_clean)
                append_math_to_paragraph(
                    para,
                    math_part,
                    dict_omml=dict_omml,
                    color=math_col,
                    underline=underline,
                )
                if tail_unit:
                    emit_safe_text(
                        para,
                        tail_unit,
                        color=math_col,
                        bold=bold,
                        italic=italic,
                        underline=underline,
                    )
        elif tok.startswith("`") and tok.endswith("`"):
            emit_safe_text(
                para,
                tok[1:-1],
                color=lcolor_stack[-1],
                bold=bold,
                italic=italic,
                underline=underline,
            )

    if pos < len(text):
        emit_safe_text(
            para,
            text[pos:],
            color=lcolor_stack[-1],
            bold=bold,
            italic=italic,
            underline=underline,
        )


RE_CAPTION_SENT_SPLIT = re.compile(
    r"(?<!\bFig)(?<!\bFigs)(?<!\bEq)(?<!\bEqs)(?<!\bRef)(?<!\bRefs)"
    r"(?<!\bExp)(?<!\bSim)(?<!\bal)(?<!\bvs)(?<!\be\.g)(?<!\bi\.e)\.\s+(?=[A-Z]|\([a-z])"
)


def format_caption_markdown(caption_md: str, keep_diff_red: bool = False) -> str:
    """Normalize caption markdown to AM style: bold 'Fig. R<N>. <first sentence>.' and subpanel tags."""
    s = caption_md.strip()
    if not keep_diff_red:
        s = re.sub(r'<span style="color:#D93025">(.*?)</span>', r"\1", s)
    m = re.match(r"^\*\*((?:Fig\.|Figure|Table)\s*R?\d+\.)\*\*\s*(.+)$", s)
    if not m:
        return s
    fig_tag, rest = m.group(1), m.group(2)
    m_split = RE_CAPTION_SENT_SPLIT.search(rest)
    if m_split:
        title_sent = rest[: m_split.start() + 1]
        body = rest[m_split.end() :]
        body = re.sub(r"(\([a-z](?:[–\-][a-z]|,\s*[a-z])*\))", r"**\1**", body)
        return f"**{fig_tag} {title_sent}** {body}"
    return f"**{fig_tag} {rest}**"


def truncate_closing_tail(closing_html: str) -> str:
    """Truncate a red-underlined closing sentence right after ', we' and append '…'."""
    m_wrap = re.match(r'^(<u><span style="color:#D93025">)(.*?)(</span></u>)$', closing_html.strip(), flags=re.S)
    if not m_wrap:
        return closing_html
    prefix, inner, suffix = m_wrap.group(1), m_wrap.group(2), m_wrap.group(3)
    m_head = re.match(r"^(.*?,\s*we)\b", inner)
    if not m_head:
        return closing_html
    return f"{prefix}{m_head.group(1)} \u2026{suffix}"


# ---------------------------------------------------------------------------
# Structured Markdown Response Letter parser
# ---------------------------------------------------------------------------


def parse_markdown_rl(path_md: Path) -> dict[str, Any]:
    """Parse Markdown Response Letter into cover blocks and per-reviewer structured items."""
    text = path_md.read_text(encoding="utf-8")
    lraw_blocks = [b.strip() for b in re.split(r"\r?\n\s*\r?\n", text) if b.strip()]

    title = "Point-by-point Response to the Reviewers"
    lcover: list[str] = []
    lreviewers: list[dict[str, Any]] = []
    lsignature: list[str] = []

    cur_rev: dict[str, Any] | None = None
    cur_item: dict[str, Any] | None = None
    in_signature = False

    for idx, blk in enumerate(lraw_blocks):
        if blk.startswith("# ") and idx == 0:
            title = blk[2:].strip()
            continue
        if blk.startswith("## Reviewer #"):
            m_rev = re.match(r"^##\s+(Reviewer\s+#(\d+))", blk)
            if not m_rev:
                fail(f"Cannot parse reviewer header: {blk}")
            cur_rev = {
                "heading": m_rev.group(1),
                "rev_num": int(m_rev.group(2)),
                "general_comment": None,
                "general_thanks": None,
                "items": [],
            }
            lreviewers.append(cur_rev)
            cur_item = None
            continue
        if cur_rev is None:
            if not blk.startswith("> **Internal drafting note") and blk != "---":
                lcover.append(blk)
            continue

        if blk.startswith("Sincerely,") or blk.startswith("此致敬礼"):
            in_signature = True
        if in_signature:
            lsignature.append(blk)
            continue
        if blk == "---":
            continue
        if blk.startswith("### "):
            continue

        is_rev_quote = blk.startswith('<span style="color:#2F5496"><i>')
        if is_rev_quote:
            nxt_blk = None
            for j in range(idx + 1, len(lraw_blocks)):
                cand = lraw_blocks[j]
                if cand != "---" and not cand.startswith("### "):
                    nxt_blk = cand
                    break
            is_response_next = nxt_blk is not None and (
                nxt_blk.startswith("**Response:**") or nxt_blk.startswith("**回复：**")
            )
            if not is_response_next and cur_rev["general_comment"] is None and not cur_rev["items"]:
                cur_rev["general_comment"] = blk
                cur_item = None
            else:
                q_num = len(cur_rev["items"]) + 1
                cur_item = {
                    "id": f"R{cur_rev['rev_num']}Q{q_num}",
                    "question": blk,
                    "response_blocks": [],
                }
                cur_rev["items"].append(cur_item)
            continue

        if cur_item is None:
            if cur_rev["general_thanks"] is None:
                cur_rev["general_thanks"] = blk
            continue

        cur_item["response_blocks"].append(blk)

    return {
        "title": title,
        "cover": lcover,
        "reviewers": lreviewers,
        "signature": lsignature,
    }


def collect_all_formulas(
    dict_parsed: dict[str, Any], skip_cover: bool, set_include: set[str] | None
) -> list[tuple[str, bool]]:
    """Collect every inline ($...$, is_display=False) and display ($$...$$, is_display=True) formula."""
    lformula: list[tuple[str, bool]] = []

    def _scan_text(txt: str | None) -> None:
        if not txt:
            return
        m_disp = RE_DISPLAY_MATH.match(txt.strip())
        if m_disp:
            expr_clean, _ = strip_math_color_wrapper(m_disp.group(1))
            lformula.append((expr_clean, True))
            return
        for m in RE_INLINE_MATH.finditer(txt):
            expr_clean, _ = strip_math_color_wrapper(m.group(1))
            if not is_plain_body_math(expr_clean):
                math_part, _ = split_trailing_angstrom(expr_clean)
                lformula.append((math_part, False))

    if not skip_cover:
        for blk in dict_parsed["cover"]:
            _scan_text(blk)
        for blk in dict_parsed["signature"]:
            _scan_text(blk)

    for rev in dict_parsed["reviewers"]:
        _scan_text(rev["general_comment"])
        _scan_text(rev["general_thanks"])
        for item in rev["items"]:
            _scan_text(item["question"])
            if (set_include is None) or (item["id"] in set_include):
                for blk in item["response_blocks"]:
                    _scan_text(blk)
    return lformula


def prepare_image_stream(
    path_img: Path,
    target_w_cm: float,
    img_dpi: int = DEFAULT_IMG_DPI,
    img_codec: str = DEFAULT_IMG_CODEC,
    img_quality: int = DEFAULT_IMG_QUALITY,
) -> Path | io.BytesIO:
    """Resample image to real print width x dpi and encode as 4:4:4 JPEG or lossless PNG."""
    with Image.open(path_img) as im:
        w_px, h_px = im.size
        width_inch = target_w_cm / 2.54
        dpi_val = img_dpi if img_dpi > 0 else 300
        nw = min(w_px, max(1, round(width_inch * img_dpi))) if img_dpi > 0 else w_px
        nh = round(h_px * nw / w_px) if nw < w_px else h_px
        if (nw >= w_px) and (img_codec != "jpeg"):
            return path_img

        im_s = im.resize((nw, nh), Image.Resampling.LANCZOS) if nw < w_px else im
        if im_s.mode in ("RGBA", "LA") or (im_s.mode == "P" and "transparency" in im_s.info):
            bg = Image.new("RGB", im_s.size, (255, 255, 255))
            im_rgba = im_s.convert("RGBA")
            bg.paste(im_rgba, mask=im_rgba.split()[-1])
            im_out = bg
        else:
            im_out = im_s.convert("RGB")
        buf = io.BytesIO()
        if img_codec == "jpeg":
            # 4:4:4 (subsampling=0) avoids chroma blur on thin colored curves and axis ticks
            im_out.save(
                buf, format="JPEG", quality=img_quality, subsampling=0, dpi=(dpi_val, dpi_val), optimize=True
            )
        else:
            im_out.save(buf, format="PNG", optimize=True, dpi=(dpi_val, dpi_val))
        buf.seek(0)
        return buf


def add_inline_figure(
    doc: Document,
    path_img: Path,
    img_dpi: int = DEFAULT_IMG_DPI,
    img_codec: str = DEFAULT_IMG_CODEC,
    img_quality: int = DEFAULT_IMG_QUALITY,
) -> None:
    """Insert a centered inline figure with single/auto spacing (never clipped!) and keep_with_next."""
    if not path_img.exists():
        fail(f"Image not found: {path_img}")
    with Image.open(path_img) as im:
        w_px, h_px = im.size
    aspect = float(w_px) / max(float(h_px), 1.0)
    if aspect >= 1.15:
        target_w_cm = MAX_IMG_W_CM
    else:
        target_w_cm = max(10.5, min(MAX_IMG_W_CM, MAX_IMG_W_CM * aspect / 1.15))
    target_h_cm = target_w_cm / aspect
    if target_h_cm > MAX_IMG_H_CM:
        target_h_cm = MAX_IMG_H_CM
        target_w_cm = target_h_cm * aspect

    img_stream = prepare_image_stream(
        path_img, target_w_cm=target_w_cm, img_dpi=img_dpi, img_codec=img_codec, img_quality=img_quality
    )

    para = doc.add_paragraph()
    configure_paragraph(
        para,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        first_line_cm=0.0,
        fixed_line_pt=None,  # CRITICAL: image paragraph MUST use single/auto spacing
        space_before_pt=6.0,
        space_after_pt=3.0,
        keep_with_next=True,
    )
    run = para.add_run()
    run.add_picture(img_stream if isinstance(img_stream, io.BytesIO) else str(img_stream), width=Cm(target_w_cm))


def add_reviewer_quote_paragraphs(
    doc: Document,
    quote_html: str,
    dict_omml: dict[tuple[str, bool], etree._Element],
    dict_ref_links: dict[str, Any],
    fixed_line_pt: float = DEFAULT_FIXED_LINE_PT,
    first_para_style: str | None = None,
    keep_with_next_last: bool = True,
    keep_together_all: bool = False,
    keep_diff_red: bool = False,
    page_break_before_first: bool = False,
) -> None:
    """Split <br> inside reviewer quotes into distinct paragraphs to avoid justified soft-break stretching.

    When `first_para_style="Heading 2"`, the opening paragraph of each Question appears in Word's
    Navigation Pane under its Reviewer #N Heading 1, while keeping the exact 12 pt dark-blue italic look.
    """
    m_wrap = re.match(r'^<span style="color:#2F5496"><i>(.*)</i></span>$', quote_html.strip(), flags=re.S)
    if m_wrap:
        lparts = [p.strip() for p in re.split(r"<br\s*/?>\s*\r?\n?", m_wrap.group(1)) if p.strip()]
        lwraps = [f'<span style="color:#2F5496"><i>{p}</i></span>' for p in lparts]
    else:
        lwraps = [quote_html.strip()]

    for pidx, part_html in enumerate(lwraps):
        is_last = pidx == len(lwraps) - 1
        use_style = first_para_style if (pidx == 0 and first_para_style) else None
        p = doc.add_paragraph(style=use_style) if use_style else doc.add_paragraph()
        configure_paragraph(
            p,
            align=WD_ALIGN_PARAGRAPH.JUSTIFY,
            fixed_line_pt=fixed_line_pt,
            keep_with_next=(keep_with_next_last if is_last else True),
            keep_together=keep_together_all,
        )
        if pidx == 0 and page_break_before_first:
            p.paragraph_format.page_break_before = True
        append_rich_text(p, part_html, dict_omml=dict_omml, keep_diff_red=keep_diff_red)


def build_word_rl(
    path_md: Path,
    path_out: Path,
    skip_cover: bool = False,
    set_include: set[str] | None = None,
    keep_diff_red: bool = False,
    reviewer_page_break: bool = True,
    question_page_break: bool = True,
    blank_closing_tail: bool = False,
    fixed_line_pt: float = DEFAULT_FIXED_LINE_PT,
    path_ref_links: Path | None = None,
    custom_title: str | None = None,
    img_dpi: int = DEFAULT_IMG_DPI,
    img_codec: str = DEFAULT_IMG_CODEC,
    img_quality: int = DEFAULT_IMG_QUALITY,
) -> dict[str, Any]:
    """Build the formatted .docx Response Letter and return summary metrics."""
    dict_parsed = parse_markdown_rl(path_md)
    dict_ref_links = load_ref_links(path_ref_links)
    lformula = collect_all_formulas(dict_parsed, skip_cover=skip_cover, set_include=set_include)
    dict_omml = batch_convert_latex_to_omml(lformula)

    doc = Document()

    # Configure A4 page & margins
    sec = doc.sections[0]
    sec.page_width = Cm(PAGE_W_CM)
    sec.page_height = Cm(PAGE_H_CM)
    sec.top_margin = Cm(MARGIN_TB_CM)
    sec.bottom_margin = Cm(MARGIN_TB_CM)
    sec.left_margin = Cm(MARGIN_LR_CM)
    sec.right_margin = Cm(MARGIN_LR_CM)
    sec.header_distance = Cm(1.50)
    sec.footer_distance = Cm(1.75)
    add_page_number_footer(sec)

    configure_base_styles(doc, fixed_line_pt=fixed_line_pt)
    ensure_math_settings(doc)

    # Document title (AM style: 12 pt bold, left, followed by 1 empty paragraph)
    p_title = doc.add_paragraph()
    configure_paragraph(p_title, align=WD_ALIGN_PARAGRAPH.LEFT, fixed_line_pt=fixed_line_pt, keep_with_next=True)
    emit_safe_text(p_title, custom_title or dict_parsed["title"], bold=True)
    p_sp = doc.add_paragraph()
    configure_paragraph(p_sp, fixed_line_pt=fixed_line_pt)

    # Optional cover letter
    if not skip_cover and dict_parsed["cover"]:
        for blk in dict_parsed["cover"]:
            p = doc.add_paragraph()
            configure_paragraph(p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, fixed_line_pt=fixed_line_pt)
            txt_linked = inject_reference_links(blk.replace("  \n", "<br>").replace("\n", "<br>"), dict_ref_links)
            append_rich_text(p, txt_linked, dict_omml=dict_omml, keep_diff_red=keep_diff_red)
        p_sp2 = doc.add_paragraph()
        configure_paragraph(p_sp2, fixed_line_pt=fixed_line_pt)

    n_filled = 0
    n_blank = 0
    n_images = 0
    n_q_headings = 0
    n_cap_headings = 0

    for rev_idx, rev in enumerate(dict_parsed["reviewers"]):
        if rev_idx > 0 and reviewer_page_break:
            doc.add_page_break()

        # Reviewer #N Heading 1 (outlineLvl=0, 12 pt bold + single underline)
        p_rev = doc.add_paragraph(style="Heading 1")
        configure_paragraph(p_rev, align=WD_ALIGN_PARAGRAPH.LEFT, fixed_line_pt=fixed_line_pt, keep_with_next=True)
        emit_safe_text(p_rev, rev["heading"], color=RGB_BLACK, bold=True, underline=True)

        if rev["general_comment"]:
            add_reviewer_quote_paragraphs(
                doc,
                rev["general_comment"],
                dict_omml=dict_omml,
                dict_ref_links=dict_ref_links,
                fixed_line_pt=fixed_line_pt,
                first_para_style=None,
                keep_with_next_last=bool(rev["general_thanks"]),
                keep_together_all=False,
                keep_diff_red=keep_diff_red,
            )

        if rev["general_thanks"]:
            p_gt = doc.add_paragraph()
            configure_paragraph(p_gt, align=WD_ALIGN_PARAGRAPH.JUSTIFY, fixed_line_pt=fixed_line_pt)
            append_rich_text(p_gt, rev["general_thanks"], dict_omml=dict_omml, keep_diff_red=keep_diff_red)

        if rev["general_comment"] or rev["general_thanks"]:
            p_gap = doc.add_paragraph()
            configure_paragraph(p_gap, fixed_line_pt=fixed_line_pt)

        for item_idx, item in enumerate(rev["items"]):
            item_id = item["id"]
            if item_idx > 0 and not question_page_break:
                p_gap = doc.add_paragraph()
                configure_paragraph(p_gap, fixed_line_pt=fixed_line_pt)

            include_resp = (set_include is None) or (item_id in set_include)

            # Reviewer question verbatim: opening paragraph uses Heading 2 for Word Navigation Pane
            add_reviewer_quote_paragraphs(
                doc,
                item["question"],
                dict_omml=dict_omml,
                dict_ref_links=dict_ref_links,
                fixed_line_pt=fixed_line_pt,
                first_para_style="Heading 2",
                keep_with_next_last=True,
                keep_together_all=(not include_resp),
                keep_diff_red=keep_diff_red,
                page_break_before_first=(item_idx > 0 and question_page_break),
            )
            n_q_headings += 1

            if not include_resp:
                n_blank += 1
                p_blank = doc.add_paragraph()
                configure_paragraph(p_blank, align=WD_ALIGN_PARAGRAPH.JUSTIFY, fixed_line_pt=fixed_line_pt)
                emit_safe_text(p_blank, "Response: ", color=RGB_BLACK, bold=True)
                continue

            n_filled += 1
            seen_first_resp_para = False
            lresp_blks = item["response_blocks"]
            for bidx, blk in enumerate(lresp_blks):
                nxt_is_quote = (bidx + 1 < len(lresp_blks)) and lresp_blks[bidx + 1].startswith("> ")

                m_disp = RE_DISPLAY_MATH.match(blk.strip())
                if m_disp:
                    append_display_equation(doc, m_disp.group(1), dict_omml=dict_omml, keep_diff_red=keep_diff_red)
                    continue

                m_img = re.match(r"^!\[([^\]]+)\]\(([^)]+)\)$", blk)
                if m_img:
                    path_img = (path_md.parent / m_img.group(2)).resolve()
                    add_inline_figure(
                        doc, path_img, img_dpi=img_dpi, img_codec=img_codec, img_quality=img_quality
                    )
                    n_images += 1
                    continue

                # Figure caption OR Table title -> Heading 3 (outlineLvl=2) for Word Navigation Pane
                if re.match(r"^\*\*(?:<span[^>]*>)?(?:Fig\.|Figure|Table)\s*R?\d+\.", blk):
                    is_table_title = bool(re.match(r"^\*\*(?:<span[^>]*>)?Table\s*R?\d+\.", blk))
                    p_cap = doc.add_paragraph(style="Heading 3")
                    configure_paragraph(
                        p_cap,
                        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
                        first_line_cm=0.0,
                        fixed_line_pt=fixed_line_pt,
                        space_after_pt=6.0 if not is_table_title else 3.0,
                        keep_with_next=is_table_title,
                        keep_together=True,
                    )
                    cap_clean = re.sub(
                        r"\*\*<span[^>]*>((?:Fig\.|Figure|Table)\s*R?\d+\.)</span>\*\*",
                        r"**\1**",
                        blk,
                    )
                    cap_fmt = format_caption_markdown(cap_clean, keep_diff_red=keep_diff_red)
                    cap_linked = inject_reference_links(cap_fmt, dict_ref_links)
                    append_rich_text(p_cap, cap_linked, dict_omml=dict_omml, keep_diff_red=keep_diff_red)
                    n_cap_headings += 1
                    continue

                if blk.startswith('<u><span style="color:#D93025">') and blk.endswith("</span></u>"):
                    p_cl = doc.add_paragraph()
                    configure_paragraph(
                        p_cl,
                        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
                        first_line_cm=FIRST_LINE_INDENT_CM,
                        fixed_line_pt=fixed_line_pt,
                        keep_with_next=nxt_is_quote,
                    )
                    closing_out = truncate_closing_tail(blk) if blank_closing_tail else blk
                    append_rich_text(
                        p_cl,
                        closing_out,
                        dict_omml=dict_omml,
                        keep_diff_red=True,
                        is_closing_line=True,
                    )
                    continue

                if blk.startswith("> "):
                    quote_text = re.sub(r"^>\s*", "", blk, flags=re.M)
                    p_qt = doc.add_paragraph()
                    configure_paragraph(
                        p_qt,
                        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
                        first_line_cm=0.0,
                        left_indent_cm=FIRST_LINE_INDENT_CM,
                        fixed_line_pt=fixed_line_pt,
                        space_before_pt=4.0,
                        space_after_pt=4.0,
                        keep_together=False,
                    )
                    add_left_accent_border(p_qt, hex_color="0070C0")
                    quote_linked = inject_reference_links(quote_text, dict_ref_links)
                    append_rich_text(p_qt, quote_linked, dict_omml=dict_omml, keep_diff_red=keep_diff_red)
                    continue

                # Regular response paragraph
                is_first = (not seen_first_resp_para) and (
                    blk.startswith("**Response:**") or blk.startswith("**回复：**")
                )
                seen_first_resp_para = True
                p_body = doc.add_paragraph()
                configure_paragraph(
                    p_body,
                    align=WD_ALIGN_PARAGRAPH.JUSTIFY,
                    first_line_cm=0.0 if is_first else FIRST_LINE_INDENT_CM,
                    fixed_line_pt=fixed_line_pt,
                )
                body_linked = inject_reference_links(blk, dict_ref_links)
                append_rich_text(p_body, body_linked, dict_omml=dict_omml, keep_diff_red=keep_diff_red)

    if not skip_cover and dict_parsed["signature"]:
        p_gap = doc.add_paragraph()
        configure_paragraph(p_gap, fixed_line_pt=fixed_line_pt)
        for blk in dict_parsed["signature"]:
            p_sig = doc.add_paragraph()
            configure_paragraph(p_sig, align=WD_ALIGN_PARAGRAPH.LEFT, fixed_line_pt=fixed_line_pt)
            append_rich_text(
                p_sig,
                blk.replace("  \n", "<br>").replace("\n", "<br>"),
                dict_omml=dict_omml,
                keep_diff_red=keep_diff_red,
            )

    path_out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path_out))
    return {
        "path_out": str(path_out),
        "reviewers": len(dict_parsed["reviewers"]),
        "question_headings": n_q_headings,
        "caption_headings": n_cap_headings,
        "filled_items": n_filled,
        "blank_items": n_blank,
        "unique_formulas": len(dict_omml),
        "images": n_images,
    }


def parse_args() -> argparse.Namespace:
    """Build single-dash underscore CLI parser per p-code-style."""
    parser = argparse.ArgumentParser(description="Convert Markdown Response Letter to AM-style Word (.docx).")
    parser.add_argument("-input", required=True, help="Path to source Markdown Response Letter.")
    parser.add_argument("-output", required=True, help="Path to output .docx file.")
    parser.add_argument("-skip_cover", action="store_true", help="Skip cover letter and opening metadata/signature.")
    parser.add_argument(
        "-include_items",
        default="",
        help="Comma-separated item IDs to fill (e.g. R1Q1,R1Q2,R1Q5,R2Q1,R2Q2,R3Q1,R4Q1); others leave Response blank.",
    )
    parser.add_argument(
        "-keep_diff_red",
        action="store_true",
        help="Keep draft diff red (#D93025) in body prose instead of rendering clean black.",
    )
    parser.add_argument(
        "-no_reviewer_page_break",
        action="store_true",
        help="Do not insert page breaks between Reviewer sections.",
    )
    parser.add_argument(
        "-no_question_page_break",
        action="store_true",
        help="Do not insert page breaks before subsequent Question headings within each Reviewer.",
    )
    parser.add_argument(
        "-blank_closing_tail",
        action="store_true",
        help='Truncate red closing sentences after ", we" with "…" (for drafts before manuscript edits are finalized).',
    )
    parser.add_argument(
        "-line_spacing_pt",
        type=float,
        default=DEFAULT_FIXED_LINE_PT,
        help=f"Exact fixed line spacing in pt for prose/headings/captions (default: {DEFAULT_FIXED_LINE_PT}).",
    )
    parser.add_argument(
        "-ref_links",
        default="",
        help="Optional JSON mapping file for Ref. [N] and parenthetical citation DOI/URL hyperlinks.",
    )
    parser.add_argument("-title", default="", help="Optional custom document title.")
    parser.add_argument(
        "-img_dpi",
        type=int,
        default=DEFAULT_IMG_DPI,
        help=f"Resample embedded figures to real print width x dpi (0 = keep original; default: {DEFAULT_IMG_DPI}).",
    )
    parser.add_argument(
        "-img_codec",
        choices=["jpeg", "png"],
        default=DEFAULT_IMG_CODEC,
        help=f"Embedded figure codec: jpeg (4:4:4 subsampling=0, compact ~3 MB) or png (lossless; default: {DEFAULT_IMG_CODEC}).",
    )
    parser.add_argument(
        "-img_quality",
        type=int,
        default=DEFAULT_IMG_QUALITY,
        help=f"JPEG quality when -img_codec jpeg (1-100; default: {DEFAULT_IMG_QUALITY}).",
    )
    return parser.parse_args()


def main() -> None:
    ### check
    args = parse_args()
    path_in = Path(args.input).resolve()
    path_out = Path(args.output).resolve()
    if not path_in.exists():
        fail(f"Input Markdown not found: {path_in}")
    if args.line_spacing_pt <= 0:
        fail(f"-line_spacing_pt must be positive, got {args.line_spacing_pt}")
    if args.img_dpi < 0:
        fail(f"-img_dpi must be non-negative, got {args.img_dpi}")
    if not (1 <= args.img_quality <= 100):
        fail(f"-img_quality must be in [1, 100], got {args.img_quality}")
    path_ref = Path(args.ref_links).resolve() if args.ref_links.strip() else None
    ### to here

    ### prepare
    set_include: set[str] | None = None
    if args.include_items.strip():
        set_include = {tok.strip().upper() for tok in args.include_items.split(",") if tok.strip()}

    print("================ ▶️  Converting Markdown Response Letter to Word (.docx)")
    print(f"📁 Input : {path_in}")
    print(f"📁 Output: {path_out}")
    print(f"📍 Fixed line spacing: exact {args.line_spacing_pt:.1f} pt (styles + prose + captions; images=single)")
    print(
        f"📍 Figure compression: dpi={args.img_dpi} (0=original), codec={args.img_codec}"
        + (f" (4:4:4 q={args.img_quality})" if args.img_codec == "jpeg" else " (lossless)")
    )
    if set_include is not None:
        print(f"📍 Included Responses: {sorted(set_include)} (all other questions keep verbatim prompt + blank Response)")
    if args.blank_closing_tail:
        print('📍 Closing sentence mode: truncate after ", we" with "…" (source Markdown untouched)')
    if path_ref is not None:
        print(f"📍 Reference DOI links: {path_ref}")
    ### to here

    ### main
    dict_res = build_word_rl(
        path_md=path_in,
        path_out=path_out,
        skip_cover=args.skip_cover,
        set_include=set_include,
        keep_diff_red=args.keep_diff_red,
        reviewer_page_break=not args.no_reviewer_page_break,
        question_page_break=not args.no_question_page_break,
        blank_closing_tail=args.blank_closing_tail,
        fixed_line_pt=args.line_spacing_pt,
        path_ref_links=path_ref,
        custom_title=args.title or None,
        img_dpi=args.img_dpi,
        img_codec=args.img_codec,
        img_quality=args.img_quality,
    )
    print(
        f"🎉 Done: {dict_res['reviewers']} reviewers (H1), "
        f"{dict_res['question_headings']} questions (H2), "
        f"{dict_res['caption_headings']} fig/table captions (H3), "
        f"{dict_res['filled_items']} filled / {dict_res['blank_items']} blank responses, "
        f"{dict_res['unique_formulas']} unique OMML equations, "
        f"{dict_res['images']} inline images -> {dict_res['path_out']}"
    )
    ### to here


if __name__ == "__main__":
    main()
