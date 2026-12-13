#!/usr/bin/env python3
"""Convert a Markdown Response Letter into an AM-style publication Word (.docx) document.

Design rules:
    - Page setup matches Acta Materialia 2026 baseline: A4 portrait, 2.54 cm top/bottom,
      3.175 cm left/right (14.65 cm usable width), centered 9 pt Times New Roman page number footer.
    - All prose uses Times New Roman 12 pt (eastAsia SimSun), justified, 1.5x line spacing.
    - Subscripts/superscripts strictly use native Word <w:vertAlign> (NEVER <w:position> shifts
      and NEVER Unicode superscript/subscript characters).
    - Simultaneous sub+sup (e.g., Delta E_0^{H-F}, d_i^{min}), fractions (a/6), and barred
      Miller indices ({10-10}, [1-10]) use native OOXML OMML (<m:oMath>) for crisp cross-platform
      rendering and native Word equation editing on Windows and macOS.
    - All inline images enforce keep_with_next=True so figures and captions never split across pages.

Functions:
    parse_markdown_rl: Parse structured Markdown Response Letter into title, reviewers, and Q/R items.
    should_use_omml: Decide whether a LaTeX math expression requires OMML vs native TNR vertAlign.
    append_math_to_paragraph: Render an inline LaTeX math span into native Word runs or <m:oMath>.
    append_rich_text: Parse inline Markdown/HTML formatting (bold, italic, underline, span color, math).
    build_word_rl: Assemble the complete .docx document with optional cover skipping and partial responses.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

from PIL import Image
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor


# Layout constants calibrated to Acta Materialia 2026 Response Letter
PAGE_W_CM = 21.0
PAGE_H_CM = 29.7
MARGIN_TB_CM = 2.54
MARGIN_LR_CM = 3.175
USABLE_W_CM = PAGE_W_CM - 2.0 * MARGIN_LR_CM  # 14.65 cm
FIRST_LINE_INDENT_CM = 0.85  # ~480 twips (2 characters at 12 pt)
MAX_IMG_W_CM = 14.5
MAX_IMG_H_CM = 18.8

RGB_BLACK = RGBColor(0x00, 0x00, 0x00)
RGB_REVIEWER = RGBColor(0x2F, 0x54, 0x96)
RGB_RED_CLOSING = RGBColor(0xFF, 0x00, 0x00)
RGB_RED_DIFF = RGBColor(0xD9, 0x30, 0x25)
RGB_BLUE_QUOTE = RGBColor(0x00, 0x70, 0xC0)

MATH_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

DICT_LATEX_SYMBOLS = {
    r"\Delta": "\u0394",
    r"\varepsilon": "\u03b5",
    r"\epsilon": "\u03b5",
    r"\gamma": "\u03b3",
    r"\sigma": "\u03c3",
    r"\alpha": "\u03b1",
    r"\beta": "\u03b2",
    r"\eta": "\u03b7",
    r"\xi": "\u03be",
    r"\rho": "\u03c1",
    r"\parallel": "\u2225",
    r"\perp": "\u22a5",
    r"\AA": "\u00c5",
    r"\circ": "\u00b0",
    r"\pm": "\u00b1",
    r"\times": "\u00d7",
    r"\ge": "\u2265",
    r"\geq": "\u2265",
    r"\le": "\u2264",
    r"\leq": "\u2264",
    r"\to": "\u2192",
    r"\rightarrow": "\u2192",
    r"\leftarrow": "\u2190",
    r"\approx": "\u2248",
    r"\sim": "~",
    r"\langle": "\u27e8",
    r"\rangle": "\u27e9",
    r"\lvert": "|",
    r"\rvert": "|",
    r"\gtrsim": "\u2273",
    r"\lesssim": "\u2272",
    r"\{": "{",
    r"\}": "}",
    r"\%": "%",
    r"\,": "\u2009",
    r"\;": " ",
    r"\ ": " ",
    r"\!": "",
    r"\min": "min",
    r"\max": "max",
}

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


def fail(msg: str) -> None:
    """Print standardized error message and abort."""
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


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
    buf = []
    for ch in text:
        if ch in DICT_FORBIDDEN_UNI_SUBSUP and vert_align is None:
            if buf:
                run = para.add_run("".join(buf))
                set_run_font(run, color=color, bold=bold, italic=italic, underline=underline)
                buf = []
            base_ch, va = DICT_FORBIDDEN_UNI_SUBSUP[ch]
            run = para.add_run(base_ch)
            set_run_font(run, color=color, bold=bold, italic=italic, underline=underline, vert_align=va)
        else:
            buf.append(ch)
    if buf:
        run = para.add_run("".join(buf))
        set_run_font(
            run,
            color=color,
            bold=bold,
            italic=italic,
            underline=underline,
            vert_align=vert_align,
        )


def configure_paragraph(
    para,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.JUSTIFY,
    first_line_cm: float = 0.0,
    left_indent_cm: float = 0.0,
    line_spacing: float = 1.5,
    space_before_pt: float = 0.0,
    space_after_pt: float = 0.0,
    keep_with_next: bool = False,
    keep_together: bool = False,
) -> None:
    """Set consistent AM-style paragraph formatting with zero stray tab stops."""
    pf = para.paragraph_format
    pf.alignment = align
    pf.first_line_indent = Cm(first_line_cm) if first_line_cm else Cm(0.0)
    pf.left_indent = Cm(left_indent_cm) if left_indent_cm else Cm(0.0)
    pf.line_spacing = line_spacing
    pf.space_before = Pt(space_before_pt)
    pf.space_after = Pt(space_after_pt)
    pf.keep_with_next = keep_with_next
    pf.keep_together = keep_together


def add_left_accent_border(para, hex_color: str = "0070C0") -> None:
    """Add a subtle left vertical border in schema-valid <w:pPr> order (before spacing/ind/jc)."""
    ppr = para._p.get_or_add_pPr()
    pbdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'  <w:left w:val="single" w:sz="12" w:space="8" w:color="{hex_color}"/>'
        f"</w:pBdr>"
    )
    # In OOXML CT_PPr sequence, pBdr must appear before shd/tabs/spacing/ind/jc
    lpre_tags = {qn("w:pStyle"), qn("w:keepNext"), qn("w:keepLines"), qn("w:pageBreakBefore"), qn("w:framePr"), qn("w:widowControl"), qn("w:numPr"), qn("w:suppressLineNumbers")}
    insert_idx = 0
    for idx, child in enumerate(list(ppr)):
        if child.tag in lpre_tags:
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
# LaTeX inline math parser -> AST -> (Native TNR vertAlign OR Native OMML)
# ---------------------------------------------------------------------------


def extract_braced(s: str, idx: int) -> tuple[str, int]:
    """Extract content inside balanced {...} starting at idx."""
    if idx >= len(s) or s[idx] != "{":
        return "", idx
    depth = 0
    start = idx + 1
    pos = idx
    while pos < len(s):
        if s[pos] == "{" and (pos == 0 or s[pos - 1] != "\\"):
            depth += 1
        elif s[pos] == "}" and (pos == 0 or s[pos - 1] != "\\"):
            depth -= 1
            if depth == 0:
                return s[start:pos], pos + 1
        pos += 1
    return s[start:], len(s)


def parse_math_atom(s: str, idx: int) -> tuple[dict[str, Any], int]:
    """Parse one atomic LaTeX math token starting at idx."""
    n = len(s)
    if idx >= n:
        return {"kind": "empty"}, idx
    ch = s[idx]
    if ch == "{":
        inner, nxt = extract_braced(s, idx)
        return {"kind": "group", "nodes": parse_math_nodes(inner)}, nxt
    if ch == "\\":
        # Escaped single non-letter symbol (\{, \}, \%, \,, \;, \ , \!)
        if idx + 1 < n and not s[idx + 1].isalpha():
            cmd = s[idx : idx + 2]
            sym = DICT_LATEX_SYMBOLS.get(cmd, s[idx + 1])
            return {"kind": "sym", "text": sym}, idx + 2
        end = idx + 1
        while end < n and s[end].isalpha():
            end += 1
        cmd = s[idx:end]
        if cmd in (r"\mathrm", r"\text", r"\textbf", r"\mathbf", r"\boldsymbol"):
            if end < n and s[end] == "{":
                inner, nxt = extract_braced(s, end)
                style = "bold" if cmd in (r"\mathbf", r"\boldsymbol", r"\textbf") else "roman"
                return {"kind": "styled", "style": style, "nodes": parse_math_nodes(inner, force_roman=(style == "roman"))}, nxt
        if cmd in (r"\bar", r"\overline"):
            if end < n and s[end] == "{":
                inner, nxt = extract_braced(s, end)
                return {"kind": "bar", "nodes": parse_math_nodes(inner)}, nxt
        if cmd == r"\frac":
            num_s, pos1 = extract_braced(s, end)
            den_s, pos2 = extract_braced(s, pos1)
            return {
                "kind": "frac",
                "num": parse_math_nodes(num_s),
                "den": parse_math_nodes(den_s),
            }, pos2
        if cmd in DICT_LATEX_SYMBOLS:
            return {"kind": "sym", "text": DICT_LATEX_SYMBOLS[cmd]}, end
        # Fallback: strip leading backslash so no raw LaTeX leaks
        return {"kind": "sym", "text": cmd[1:]}, end
    return {"kind": "char", "text": ch}, idx + 1


def parse_math_nodes(s: str, force_roman: bool = False) -> list[dict[str, Any]]:
    """Parse a LaTeX math string into a list of structured AST nodes."""
    lnode: list[dict[str, Any]] = []
    idx = 0
    n = len(s)
    while idx < n:
        ch = s[idx]
        if ch.isspace():
            # Preserve space inside \text{} or between words/units
            if force_roman:
                lnode.append({"kind": "sym", "text": " "})
            idx += 1
            continue
        atom, idx = parse_math_atom(s, idx)
        if force_roman and atom["kind"] == "char":
            atom = {"kind": "sym", "text": atom["text"]}

        # Attach trailing primes (') and/or _sub / ^sup in any order
        sub_nodes = None
        sup_nodes = None
        while idx < n:
            if s[idx] == "'":
                lnode.append(atom)
                atom = {"kind": "sym", "text": "\u2032"}
                idx += 1
                continue
            if s[idx] == "_":
                idx += 1
                sub_atom, idx = parse_math_atom(s, idx)
                sub_nodes = sub_atom["nodes"] if sub_atom["kind"] == "group" else [sub_atom]
            elif s[idx] == "^":
                idx += 1
                sup_atom, idx = parse_math_atom(s, idx)
                sup_nodes = sup_atom["nodes"] if sup_atom["kind"] == "group" else [sup_atom]
            else:
                break

        if sub_nodes is not None and sup_nodes is not None:
            lnode.append({"kind": "subsup", "base": atom, "sub": sub_nodes, "sup": sup_nodes})
        elif sub_nodes is not None:
            lnode.append({"kind": "sub", "base": atom, "sub": sub_nodes})
        elif sup_nodes is not None:
            lnode.append({"kind": "sup", "base": atom, "sup": sup_nodes})
        else:
            lnode.append(atom)
    return lnode


def has_omml_construct(lnode: list[dict[str, Any]]) -> bool:
    """Return True if AST contains simultaneous sub+sup, fraction, or overbar."""
    for node in lnode:
        kind = node["kind"]
        if kind in ("subsup", "frac", "bar"):
            return True
        if kind in ("group", "styled") and has_omml_construct(node["nodes"]):
            return True
        if kind == "sub":
            if has_omml_construct([node["base"]]) or has_omml_construct(node["sub"]):
                return True
        if kind == "sup":
            if has_omml_construct([node["base"]]) or has_omml_construct(node["sup"]):
                return True
    return False


def _m_elem(tag: str) -> OxmlElement:
    """Create an OMML element in the math namespace."""
    el = OxmlElement(f"m:{tag}")
    return el


def _make_omml_r(
    text: str,
    color: RGBColor,
    bold: bool = False,
    roman: bool = False,
    underline: bool = False,
) -> OxmlElement:
    """Create an OMML <m:r> run with Cambria Math 12 pt and inherited text color/underline."""
    mr = _m_elem("r")
    mrpr = _m_elem("rPr")
    if roman and bold:
        sty = _m_elem("sty")
        sty.set(f"{{{MATH_NS}}}val", "b")
        mrpr.append(sty)
    elif roman:
        sty = _m_elem("sty")
        sty.set(f"{{{MATH_NS}}}val", "p")
        mrpr.append(sty)
    elif bold:
        sty = _m_elem("sty")
        sty.set(f"{{{MATH_NS}}}val", "bi")
        mrpr.append(sty)
    if len(mrpr):
        mr.append(mrpr)

    wrpr = OxmlElement("w:rPr")
    rfonts = OxmlElement("w:rFonts")
    rfonts.set(qn("w:ascii"), "Cambria Math")
    rfonts.set(qn("w:hAnsi"), "Cambria Math")
    rfonts.set(qn("w:cs"), "Cambria Math")
    wrpr.append(rfonts)
    if bold:
        wrpr.append(OxmlElement("w:b"))
    if underline:
        u_el = OxmlElement("w:u")
        u_el.set(qn("w:val"), "single")
        wrpr.append(u_el)
    col_el = OxmlElement("w:color")
    col_el.set(qn("w:val"), str(color))
    wrpr.append(col_el)
    sz_el = OxmlElement("w:sz")
    sz_el.set(qn("w:val"), "24")
    wrpr.append(sz_el)
    szcs_el = OxmlElement("w:szCs")
    szcs_el.set(qn("w:val"), "24")
    wrpr.append(szcs_el)
    mr.append(wrpr)

    mt = _m_elem("t")
    mt.set(qn("xml:space"), "preserve")
    mt.text = text
    mr.append(mt)
    return mr


def _nodes_to_omml(
    parent: OxmlElement,
    lnode: list[dict[str, Any]],
    color: RGBColor,
    bold: bool = False,
    force_roman: bool = False,
    underline: bool = False,
) -> None:
    """Recursively serialize AST nodes into OMML child elements."""
    for node in lnode:
        kind = node["kind"]
        if kind == "char":
            ch = node["text"]
            if ch == "-":
                ch = "\u2212"
            is_roman = force_roman or not ch.isalpha()
            parent.append(_make_omml_r(ch, color=color, bold=bold, roman=is_roman, underline=underline))
        elif kind == "sym":
            txt = node["text"].replace("-", "\u2212") if force_roman is False and node["text"] == "-" else node["text"]
            parent.append(_make_omml_r(txt, color=color, bold=bold, roman=True, underline=underline))
        elif kind == "group":
            _nodes_to_omml(parent, node["nodes"], color=color, bold=bold, force_roman=force_roman, underline=underline)
        elif kind == "styled":
            st = node["style"]
            _nodes_to_omml(
                parent,
                node["nodes"],
                color=color,
                bold=(bold or st == "bold"),
                force_roman=(force_roman or st == "roman" or st == "bold"),
                underline=underline,
            )
        elif kind == "bar":
            bar_el = _m_elem("bar")
            bar_pr = _m_elem("barPr")
            pos_el = _m_elem("pos")
            pos_el.set(f"{{{MATH_NS}}}val", "top")
            bar_pr.append(pos_el)
            bar_el.append(bar_pr)
            e_el = _m_elem("e")
            _nodes_to_omml(e_el, node["nodes"], color=color, bold=bold, force_roman=force_roman, underline=underline)
            bar_el.append(e_el)
            parent.append(bar_el)
        elif kind == "frac":
            f_el = _m_elem("f")
            num_el = _m_elem("num")
            den_el = _m_elem("den")
            _nodes_to_omml(num_el, node["num"], color=color, bold=bold, force_roman=force_roman, underline=underline)
            _nodes_to_omml(den_el, node["den"], color=color, bold=bold, force_roman=force_roman, underline=underline)
            f_el.append(num_el)
            f_el.append(den_el)
            parent.append(f_el)
        elif kind == "sub":
            sub_wrap = _m_elem("sSub")
            e_el = _m_elem("e")
            sub_el = _m_elem("sub")
            _nodes_to_omml(e_el, [node["base"]], color=color, bold=bold, force_roman=force_roman, underline=underline)
            _nodes_to_omml(sub_el, node["sub"], color=color, bold=bold, force_roman=force_roman, underline=underline)
            sub_wrap.append(e_el)
            sub_wrap.append(sub_el)
            parent.append(sub_wrap)
        elif kind == "sup":
            sup_wrap = _m_elem("sSup")
            e_el = _m_elem("e")
            sup_el = _m_elem("sup")
            _nodes_to_omml(e_el, [node["base"]], color=color, bold=bold, force_roman=force_roman, underline=underline)
            _nodes_to_omml(sup_el, node["sup"], color=color, bold=bold, force_roman=force_roman, underline=underline)
            sup_wrap.append(e_el)
            sup_wrap.append(sup_el)
            parent.append(sup_wrap)
        elif kind == "subsup":
            ss_wrap = _m_elem("sSubSup")
            e_el = _m_elem("e")
            sub_el = _m_elem("sub")
            sup_el = _m_elem("sup")
            _nodes_to_omml(e_el, [node["base"]], color=color, bold=bold, force_roman=force_roman, underline=underline)
            _nodes_to_omml(sub_el, node["sub"], color=color, bold=bold, force_roman=force_roman, underline=underline)
            _nodes_to_omml(sup_el, node["sup"], color=color, bold=bold, force_roman=force_roman, underline=underline)
            ss_wrap.append(e_el)
            ss_wrap.append(sub_el)
            ss_wrap.append(sup_el)
            parent.append(ss_wrap)


def _flatten_script_text(lnode: list[dict[str, Any]]) -> list[tuple[str, bool, bool]]:
    """Flatten simple subscript/superscript nodes into (text, is_bold, is_italic) tuples."""
    lout: list[tuple[str, bool, bool]] = []
    for node in lnode:
        kind = node["kind"]
        if kind == "char":
            ch = "\u2212" if node["text"] == "-" else node["text"]
            is_it = ch.isalpha() and ch.isascii()
            lout.append((ch, False, is_it))
        elif kind == "sym":
            lout.append((node["text"], False, False))
        elif kind == "group":
            lout.extend(_flatten_script_text(node["nodes"]))
        elif kind == "styled":
            st = node["style"]
            for txt, b, _it in _flatten_script_text(node["nodes"]):
                lout.append((txt, b or (st == "bold"), False if st in ("roman", "bold") else _it))
        elif kind == "sup":
            # Handles nested 30^\circ inside \mathbf{b}_{30^\circ} -> "30°"
            lout.extend(_flatten_script_text([node["base"]]))
            lout.extend(_flatten_script_text(node["sup"]))
        elif kind == "sub":
            lout.extend(_flatten_script_text([node["base"]]))
            lout.extend(_flatten_script_text(node["sub"]))
    return lout


def _nodes_to_tnr_runs(
    para,
    lnode: list[dict[str, Any]],
    color: RGBColor,
    bold: bool = False,
    italic_context: bool = False,
    underline: bool = False,
    force_roman: bool = False,
) -> None:
    """Emit simple math AST nodes as crisp Times New Roman runs with native w:vertAlign."""
    lbin_ops = {"=", "+", "\u2212", "\u2264", "\u2265", "<", ">", "\u2248", "\u2225", "\u22a5", "\u2192", "\u2190"}
    for idx, node in enumerate(lnode):
        kind = node["kind"]
        if kind == "char":
            ch = node["text"]
            if ch == "-":
                # Unary minus at start or right after '(' / '=' / '<' / '>' / ',' vs binary minus
                prev_k = lnode[idx - 1]["kind"] if idx > 0 else None
                prev_t = lnode[idx - 1].get("text", "") if idx > 0 else ""
                is_unary = idx == 0 or (prev_k in ("char", "sym") and prev_t in ("(", "[", "=", "<", ">", ","))
                txt = "\u2212" if is_unary else " \u2212 "
                emit_safe_text(para, txt, color=color, bold=bold, italic=italic_context, underline=underline)
            elif ch in ("=", "+", "<", ">"):
                prev_k = lnode[idx - 1]["kind"] if idx > 0 else None
                prev_t = lnode[idx - 1].get("text", "") if idx > 0 else ""
                is_unary_cmp = ch in ("<", ">") and (idx == 0 or (prev_k in ("char", "sym") and prev_t == "("))
                txt = ch if is_unary_cmp else f" {ch} "
                emit_safe_text(para, txt, color=color, bold=bold, italic=italic_context, underline=underline)
            elif ch == ",":
                emit_safe_text(para, ", ", color=color, bold=bold, italic=italic_context, underline=underline)
            else:
                is_var = (not force_roman) and ch.isalpha() and ch.isascii()
                emit_safe_text(
                    para,
                    ch,
                    color=color,
                    bold=bold,
                    italic=(italic_context or is_var),
                    underline=underline,
                )
        elif kind == "sym":
            sym = node["text"]
            if sym in lbin_ops and idx > 0 and idx + 1 < len(lnode):
                # Keep compact spacing around \parallel inside subscripts or when preceded by space
                sym_out = f" {sym} " if sym not in ("\u2212",) else sym
            else:
                sym_out = sym
            emit_safe_text(para, sym_out, color=color, bold=bold, italic=italic_context, underline=underline)
        elif kind == "group":
            _nodes_to_tnr_runs(
                para,
                node["nodes"],
                color=color,
                bold=bold,
                italic_context=italic_context,
                underline=underline,
                force_roman=force_roman,
            )
        elif kind == "styled":
            st = node["style"]
            _nodes_to_tnr_runs(
                para,
                node["nodes"],
                color=color,
                bold=(bold or st == "bold"),
                italic_context=italic_context,
                underline=underline,
                force_roman=(force_roman or st in ("roman", "bold")),
            )
        elif kind == "sub":
            _nodes_to_tnr_runs(
                para,
                [node["base"]],
                color=color,
                bold=bold,
                italic_context=italic_context,
                underline=underline,
                force_roman=force_roman,
            )
            for txt, b_sub, it_sub in _flatten_script_text(node["sub"]):
                emit_safe_text(
                    para,
                    txt,
                    color=color,
                    bold=(bold or b_sub),
                    italic=(italic_context or it_sub),
                    underline=underline,
                    vert_align="sub",
                )
        elif kind == "sup":
            _nodes_to_tnr_runs(
                para,
                [node["base"]],
                color=color,
                bold=bold,
                italic_context=italic_context,
                underline=underline,
                force_roman=force_roman,
            )
            for txt, b_sup, it_sup in _flatten_script_text(node["sup"]):
                # Keep degree symbol upright at normal baseline if used standalone like 30^\circ
                if txt == "\u00b0":
                    emit_safe_text(para, txt, color=color, bold=bold, italic=italic_context, underline=underline)
                else:
                    emit_safe_text(
                        para,
                        txt,
                        color=color,
                        bold=(bold or b_sup),
                        italic=(italic_context or it_sup),
                        underline=underline,
                        vert_align="sup",
                    )


def append_math_to_paragraph(
    para,
    latex_expr: str,
    color: RGBColor = RGB_BLACK,
    bold: bool = False,
    italic_context: bool = False,
    underline: bool = False,
) -> None:
    """Render one inline LaTeX math expression into native Word XML (TNR vertAlign or OMML)."""
    lnode = parse_math_nodes(latex_expr.strip())
    if has_omml_construct(lnode):
        omath = _m_elem("oMath")
        _nodes_to_omml(omath, lnode, color=color, bold=bold, force_roman=False, underline=underline)
        para._p.append(omath)
    else:
        _nodes_to_tnr_runs(
            para,
            lnode,
            color=color,
            bold=bold,
            italic_context=italic_context,
            underline=underline,
        )


# ---------------------------------------------------------------------------
# Inline Markdown / HTML rich-text parser
# ---------------------------------------------------------------------------

RE_INLINE_TOKEN = re.compile(
    r"(<br\s*/?>|"
    r"<span\s+style=\"color:(#[0-9A-Fa-f]{6})\">|"
    r"</span>|"
    r"<u>|</u>|"
    r"<i>|</i>|"
    r"\*\*|"
    r"(?<!\*)\*(?!\*)|"
    r"\$[^$\n]+\$|"
    r"`[^`\n]+`)"
)


def append_rich_text(
    para,
    text: str,
    base_color: RGBColor = RGB_BLACK,
    base_bold: bool = False,
    base_italic: bool = False,
    base_underline: bool = False,
    keep_diff_red: bool = False,
    is_closing_line: bool = False,
) -> None:
    """Parse inline HTML spans, bold/italic/underline, backticks, and $...$ math into Word runs."""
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
        elif tok.startswith("<span"):
            hex_col = match.group(2).upper()
            if hex_col == "#D93025":
                if is_closing_line:
                    lcolor_stack.append(RGB_RED_CLOSING)
                elif keep_diff_red:
                    lcolor_stack.append(RGB_RED_DIFF)
                else:
                    lcolor_stack.append(lcolor_stack[-1])
            elif hex_col == "#2F5496":
                lcolor_stack.append(RGB_REVIEWER)
            elif hex_col == "#0070C0":
                lcolor_stack.append(RGB_BLUE_QUOTE)
            else:
                lcolor_stack.append(
                    RGBColor(int(hex_col[1:3], 16), int(hex_col[3:5], 16), int(hex_col[5:7], 16))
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
        elif tok.startswith("$") and tok.endswith("$"):
            append_math_to_paragraph(
                para,
                tok[1:-1],
                color=lcolor_stack[-1],
                bold=bold,
                italic_context=italic,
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


def format_caption_markdown(caption_md: str, keep_diff_red: bool = False) -> str:
    """Normalize caption markdown to AM style: bold 'Fig. R<N>. <first sentence>.' and subpanel tags."""
    s = caption_md.strip()
    # Strip temporary diff red spans inside captions unless explicitly requested
    if not keep_diff_red:
        s = re.sub(r'<span style="color:#D93025">(.*?)</span>', r"\1", s)
    # Remove outer ** around just Fig. R<N>. so we can bold the entire title sentence cleanly
    m = re.match(r"^\*\*(Fig\.\s*R\d+\.)\*\*\s*(.+)$", s)
    if not m:
        return s
    fig_tag, rest = m.group(1), m.group(2)
    # Split at first sentence-ending period before panel descriptions "(a" or end
    m_sent = re.match(r"^(.*?\.)\s+(\([a-z][^)]*\).*)$", rest)
    if m_sent:
        title_sent, body = m_sent.group(1), m_sent.group(2)
        # Bold panel identifiers like (a), (a–d), (d, e), (e–h)
        body = re.sub(r"(\([a-z](?:[–\-][a-z]|,\s*[a-z])*\))", r"**\1**", body)
        return f"**{fig_tag} {title_sent}** {body}"
    return f"**{fig_tag} {rest}**"


# ---------------------------------------------------------------------------
# Structured Markdown Response Letter parser
# ---------------------------------------------------------------------------


def parse_markdown_rl(path_md: Path) -> dict[str, Any]:
    """Parse Markdown Response Letter into cover blocks and per-reviewer structured items."""
    text = path_md.read_text(encoding="utf-8")
    # Split into blank-line-separated blocks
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
            # Skip optional Chinese sub-headings like ### R1-1
            continue

        is_rev_quote = blk.startswith('<span style="color:#2F5496"><i>')
        if is_rev_quote:
            # Look ahead to distinguish general evaluation vs numbered question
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


def add_inline_figure(doc: Document, path_img: Path) -> None:
    """Insert a centered inline figure scaled cleanly to usable width and height with keep_with_next."""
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

    para = doc.add_paragraph()
    configure_paragraph(
        para,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        first_line_cm=0.0,
        line_spacing=1.0,
        space_before_pt=6.0,
        space_after_pt=3.0,
        keep_with_next=True,
    )
    run = para.add_run()
    run.add_picture(str(path_img), width=Cm(target_w_cm))


def add_reviewer_quote_paragraphs(
    doc: Document,
    quote_html: str,
    keep_with_next_last: bool = True,
    keep_together_all: bool = False,
    keep_diff_red: bool = False,
) -> None:
    """Split <br> inside reviewer quotes into distinct paragraphs to avoid justified soft-break stretching."""
    # Unwrap outer <span style="color:#2F5496"><i>...</i></span> if present so each paragraph is self-contained
    m_wrap = re.match(r'^<span style="color:#2F5496"><i>(.*)</i></span>$', quote_html.strip(), flags=re.S)
    if m_wrap:
        lparts = [p.strip() for p in re.split(r"<br\s*/?>\s*\r?\n?", m_wrap.group(1)) if p.strip()]
        lwraps = [f'<span style="color:#2F5496"><i>{p}</i></span>' for p in lparts]
    else:
        lwraps = [quote_html.strip()]

    for pidx, part_html in enumerate(lwraps):
        is_last = pidx == len(lwraps) - 1
        p = doc.add_paragraph()
        configure_paragraph(
            p,
            align=WD_ALIGN_PARAGRAPH.JUSTIFY,
            keep_with_next=(keep_with_next_last if is_last else True),
            keep_together=keep_together_all,
        )
        append_rich_text(p, part_html, keep_diff_red=keep_diff_red)


def build_word_rl(
    path_md: Path,
    path_out: Path,
    skip_cover: bool = False,
    set_include: set[str] | None = None,
    keep_diff_red: bool = False,
    reviewer_page_break: bool = True,
    custom_title: str | None = None,
) -> dict[str, Any]:
    """Build the formatted .docx Response Letter and return summary metrics."""
    dict_parsed = parse_markdown_rl(path_md)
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

    # Set Normal style baseline to Times New Roman 12 pt
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Times New Roman"
    normal_style.font.size = Pt(12.0)
    normal_style.font.color.rgb = RGB_BLACK
    rpr_norm = normal_style.element.get_or_add_rPr()
    rfonts_norm = rpr_norm.find(qn("w:rFonts"))
    if rfonts_norm is None:
        rfonts_norm = OxmlElement("w:rFonts")
        rpr_norm.insert(0, rfonts_norm)
    rfonts_norm.set(qn("w:ascii"), "Times New Roman")
    rfonts_norm.set(qn("w:hAnsi"), "Times New Roman")
    rfonts_norm.set(qn("w:cs"), "Times New Roman")
    rfonts_norm.set(qn("w:eastAsia"), "宋体")

    # Document title (AM style: 12 pt bold, left/justify, followed by 1 empty paragraph)
    p_title = doc.add_paragraph()
    configure_paragraph(p_title, align=WD_ALIGN_PARAGRAPH.LEFT, keep_with_next=True)
    emit_safe_text(p_title, custom_title or dict_parsed["title"], bold=True)
    doc.add_paragraph()

    # Optional cover letter
    if not skip_cover and dict_parsed["cover"]:
        for blk in dict_parsed["cover"]:
            p = doc.add_paragraph()
            configure_paragraph(p, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
            append_rich_text(p, blk.replace("  \n", "<br>").replace("\n", "<br>"), keep_diff_red=keep_diff_red)
        doc.add_paragraph()

    n_filled = 0
    n_blank = 0
    n_images = 0

    for rev_idx, rev in enumerate(dict_parsed["reviewers"]):
        if rev_idx > 0 and reviewer_page_break:
            doc.add_page_break()

        # Reviewer #N Heading 1 overridden to AM style (12 pt bold + single underline)
        p_rev = doc.add_paragraph(style="Heading 1")
        configure_paragraph(p_rev, align=WD_ALIGN_PARAGRAPH.LEFT, keep_with_next=True)
        emit_safe_text(p_rev, rev["heading"], color=RGB_BLACK, bold=True, underline=True)

        if rev["general_comment"]:
            add_reviewer_quote_paragraphs(
                doc,
                rev["general_comment"],
                keep_with_next_last=bool(rev["general_thanks"]),
                keep_together_all=False,
                keep_diff_red=keep_diff_red,
            )

        if rev["general_thanks"]:
            p_gt = doc.add_paragraph()
            configure_paragraph(p_gt, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
            append_rich_text(p_gt, rev["general_thanks"], keep_diff_red=keep_diff_red)

        if rev["general_comment"] or rev["general_thanks"]:
            doc.add_paragraph()

        for item_idx, item in enumerate(rev["items"]):
            item_id = item["id"]
            if item_idx > 0:
                doc.add_paragraph()

            include_resp = (set_include is None) or (item_id in set_include)

            # Reviewer question verbatim (split <br> into real paragraphs so justify never stretches lines)
            add_reviewer_quote_paragraphs(
                doc,
                item["question"],
                keep_with_next_last=True,
                keep_together_all=(not include_resp),
                keep_diff_red=keep_diff_red,
            )
            if not include_resp:
                n_blank += 1
                p_blank = doc.add_paragraph()
                configure_paragraph(p_blank, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
                emit_safe_text(p_blank, "Response: ", color=RGB_BLACK, bold=True)
                continue

            n_filled += 1
            seen_first_resp_para = False
            lresp_blks = item["response_blocks"]
            for bidx, blk in enumerate(lresp_blks):
                nxt_is_quote = (bidx + 1 < len(lresp_blks)) and lresp_blks[bidx + 1].startswith("> ")
                m_img = re.match(r"^!\[([^\]]+)\]\(([^)]+)\)$", blk)
                if m_img:
                    path_img = (path_md.parent / m_img.group(2)).resolve()
                    add_inline_figure(doc, path_img)
                    n_images += 1
                    continue

                if re.match(r"^\*\*(?:<span[^>]*>)?Fig\.\s*R\d+\.", blk):
                    p_cap = doc.add_paragraph()
                    configure_paragraph(
                        p_cap,
                        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
                        first_line_cm=0.0,
                        space_after_pt=6.0,
                        keep_together=True,
                    )
                    cap_clean = re.sub(r"\*\*<span[^>]*>(Fig\.\s*R\d+\.)</span>\*\*", r"**\1**", blk)
                    cap_fmt = format_caption_markdown(cap_clean, keep_diff_red=keep_diff_red)
                    append_rich_text(p_cap, cap_fmt, keep_diff_red=keep_diff_red)
                    continue

                if blk.startswith("<u><span style=\"color:#D93025\">") and blk.endswith("</span></u>"):
                    p_cl = doc.add_paragraph()
                    configure_paragraph(
                        p_cl,
                        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
                        first_line_cm=FIRST_LINE_INDENT_CM,
                        keep_with_next=nxt_is_quote,
                    )
                    append_rich_text(p_cl, blk, keep_diff_red=True, is_closing_line=True)
                    continue

                if blk.startswith("> "):
                    quote_text = re.sub(r"^>\s*", "", blk, flags=re.M)
                    p_qt = doc.add_paragraph()
                    configure_paragraph(
                        p_qt,
                        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
                        first_line_cm=0.0,
                        left_indent_cm=FIRST_LINE_INDENT_CM,
                        space_before_pt=4.0,
                        space_after_pt=4.0,
                        keep_together=False,
                    )
                    add_left_accent_border(p_qt, hex_color="0070C0")
                    append_rich_text(p_qt, quote_text, keep_diff_red=keep_diff_red)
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
                )
                append_rich_text(p_body, blk, keep_diff_red=keep_diff_red)

    if not skip_cover and dict_parsed["signature"]:
        doc.add_paragraph()
        for blk in dict_parsed["signature"]:
            p_sig = doc.add_paragraph()
            configure_paragraph(p_sig, align=WD_ALIGN_PARAGRAPH.LEFT)
            append_rich_text(p_sig, blk.replace("  \n", "<br>").replace("\n", "<br>"), keep_diff_red=keep_diff_red)

    path_out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path_out))
    return {
        "path_out": str(path_out),
        "reviewers": len(dict_parsed["reviewers"]),
        "filled_items": n_filled,
        "blank_items": n_blank,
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
    parser.add_argument("-title", default="", help="Optional custom document title.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    path_in = Path(args.input).resolve()
    path_out = Path(args.output).resolve()
    if not path_in.exists():
        fail(f"Input Markdown not found: {path_in}")

    set_include: set[str] | None = None
    if args.include_items.strip():
        set_include = {tok.strip().upper() for tok in args.include_items.split(",") if tok.strip()}

    print("================ ▶️  Converting Markdown Response Letter to Word (.docx)")
    print(f"📁 Input : {path_in}")
    print(f"📁 Output: {path_out}")
    if set_include is not None:
        print(f"📍 Included Responses: {sorted(set_include)} (all other questions keep verbatim prompt + blank Response)")

    dict_res = build_word_rl(
        path_md=path_in,
        path_out=path_out,
        skip_cover=args.skip_cover,
        set_include=set_include,
        keep_diff_red=args.keep_diff_red,
        reviewer_page_break=not args.no_reviewer_page_break,
        custom_title=args.title or None,
    )
    print(
        f"🎉 Done: {dict_res['reviewers']} reviewers, {dict_res['filled_items']} filled responses, "
        f"{dict_res['blank_items']} blank responses, {dict_res['images']} inline images -> {dict_res['path_out']}"
    )


if __name__ == "__main__":
    main()
