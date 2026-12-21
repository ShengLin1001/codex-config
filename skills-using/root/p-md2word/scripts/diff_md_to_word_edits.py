#!/usr/bin/env python3
"""Align an authoritative Markdown file against an existing MathType-OLE .docx and generate edits.json.

Supports the dual-view Word workflow without regenerating MathType OLEs:
  - Self-review incremental view: pass -docx <prev_self_review.docx> -mode self_review
  - Advisor cumulative net view : pass -docx <baseline_after_advisor.docx> -mode for_advisor

Safe plain-text segments between MathType OLEs are emitted as localized ready-to-apply `replace`
entries; key-sentence `<u>...</u>` underlines in RL are emitted as `underline` entries; any
structural/hyperlink/new-formula mismatch is routed cleanly to `_manual_review` without risking OLEs.

Functions:
    normalize_md_inline_math: Map pure-scalar inline LaTeX to plain text and complex math to <MATH>.
    parse_markdown_paragraphs: Parse authoritative .md into comparable paragraphs, links, and underlines.
    extract_docx_paragraphs: Extract active text streams (using apply_word_track_changes) and URLs.
    align_paragraphs: Monotonically align .md paragraphs against .docx paragraphs.
    generate_edits_spec: Build declarative edits.json spec + _manual_review checklist.
    run_self_test: End-to-end synthetic verification (generate edits.json -> apply -> verify).
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from lxml import etree

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import apply_word_track_changes as awtc  # noqa: E402

W = awtc.W
R = awtc.R
ATOMIC_BARRIER = awtc.ATOMIC_BARRIER
MATH_SENTINEL = "\uE001"

RE_INLINE_MATH = re.compile(r"(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)")
RE_MD_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
RE_RAW_URL = re.compile(r"https?://[^\s)\]>]+")
RE_HTML_TAG = re.compile(r"</?(?:span|u|i|b|em|strong|sub|sup|br)(?:\s+[^>]*)?>", re.IGNORECASE)
RE_UNDERLINE_SPAN = re.compile(r"<u>(.*?)</u>", re.IGNORECASE)
RE_COLOR_LATEX = re.compile(r"\\color\{[^}]+\}\{(.*)\}$")
RE_PURE_SCALAR = re.compile(
    r"^[+\-−~\\sim\s0-9.,–\-/()\[\]{}%°^\\circ\\text\\mathrm\\,\\;\\!\\AAa-zA-Z]+$"
)
RE_COMPLEX_MATH_HINT = re.compile(
    r"(?:_|\\frac|\\bar|\\mathbf|\\boldsymbol|\\bm|\\Delta|\\gamma|\\varepsilon|\\epsilon|\\sigma|\\xi|"
    r"\\alpha|\\beta|\\theta|\\perp|\\parallel|\\langle|\\rangle|\\times|\\cdot|\\leq|\\geq|\\neq|"
    r"\\pm|\\approx|\\infty|\\sum|\\int|\\partial|\\nabla|\\rightarrow|\\to|(?<![A-Za-z])[A-Za-z]\s*=)"
)


def fail(msg: str) -> None:
    """Print an error message and exit with status 1."""
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def warn(msg: str) -> None:
    """Print a warning message without exiting."""
    print(f"⚠️  {msg}")


def _clean_latex_color_wrapper(expr: str) -> str:
    s = expr.strip()
    m = RE_COLOR_LATEX.match(s)
    if m:
        return m.group(1).strip()
    return s


def normalize_md_inline_math(expr: str) -> str:
    """Map pure-scalar/unit LaTeX to plain TNR text (matching p-md2word) and true math to MATH_SENTINEL."""
    s = _clean_latex_color_wrapper(expr)
    # Recognize simple pure-scalar/unit/plain-index expressions exported as plain TNR text
    if RE_COMPLEX_MATH_HINT.search(s):
        return MATH_SENTINEL
    # Strip known plain LaTeX wrappers
    plain = s
    plain = re.sub(r"\\text\{([^}]*)\}", r"\1", plain)
    plain = re.sub(r"\\mathrm\{([^}]*)\}", r"\1", plain)
    plain = plain.replace(r"\%", "%").replace(r"\AA", "Å").replace(r"\sim", "~")
    plain = plain.replace(r"\,", " ").replace(r"\;", " ").replace(r"\!", "")
    plain = re.sub(r"\^\{\\circ\}|\^\\circ", "°", plain)
    plain = re.sub(r"\^\{(-?\d+)\}", r"\1", plain)
    plain = re.sub(r"\^(-?\d+)", r"\1", plain)
    plain = plain.replace(r"\{", "{").replace(r"\}", "}")
    if "\\" in plain:
        return MATH_SENTINEL
    plain = re.sub(r"\s+", " ", plain).strip()
    # Single-letter math variables (e.g. $T$, $N$, $a$, $c$) are usually OLE/italic formulas
    if re.fullmatch(r"[A-Za-z]", plain):
        return MATH_SENTINEL
    if RE_PURE_SCALAR.match(plain) or re.fullmatch(r"[(\[][0-9\-\s]+[)\]]", plain):
        return plain
    return MATH_SENTINEL


def _clean_md_text_fragment(raw: str) -> str:
    """Convert a Markdown fragment into normalized plain text with MATH_SENTINEL for complex formulas."""
    s = RE_MD_LINK.sub(lambda m: m.group(1), raw)
    s = RE_INLINE_MATH.sub(lambda m: normalize_md_inline_math(m.group(1)), s)
    s = RE_HTML_TAG.sub("", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"\1", s)
    s = s.replace("\u00A0", " ")
    s = re.sub(r"[ \t]+", " ", s).strip()
    return s


def parse_markdown_paragraphs(path_md: Path) -> list[dict[str, Any]]:
    """Parse an authoritative Markdown file into logical paragraphs with links and underline metadata."""
    raw = path_md.read_text(encoding="utf-8")
    lline = raw.splitlines()
    lpara: list[dict[str, Any]] = []
    lbuf: list[str] = []
    in_frontmatter = False
    in_code_fence = False

    def flush_buf(start_line: int) -> None:
        if not lbuf:
            return
        block = " ".join(x.strip() for x in lbuf if x.strip()).strip()
        lbuf.clear()
        if not block:
            return
        if block.startswith("![") and "](" in block and block.endswith(")"):
            return
        if block.startswith("|") and block.endswith("|"):
            return
        if block.startswith("$$") and block.endswith("$$"):
            return

        # Strip heading hashes
        is_heading = block.startswith("#")
        block_clean = re.sub(r"^#{1,6}\s+", "", block)

        is_closing_red = bool(
            re.search(r"<u>\s*<span\s+style=[\"']color:\s*(?:#D93025|#FF0000|red)", block_clean, re.IGNORECASE)
        )

        # Extract non-redline key-sentence underlines
        lunderline: list[str] = []
        if not is_closing_red:
            for m_u in RE_UNDERLINE_SPAN.finditer(block_clean):
                u_norm = _clean_md_text_fragment(m_u.group(1))
                if len(u_norm) >= 12:
                    lunderline.append(u_norm)

        # Extract URLs (both Markdown links and raw http(s) URLs)
        lmd_link = [(m.group(1), m.group(2)) for m in RE_MD_LINK.finditer(block_clean)]
        lurl = sorted({u.rstrip(".,;)") for u in RE_RAW_URL.findall(block_clean)})

        norm_txt = _clean_md_text_fragment(block_clean)
        if not norm_txt:
            return
        lpara.append(
            {
                "line": start_line,
                "is_heading": is_heading,
                "is_closing_red": is_closing_red,
                "text": norm_txt,
                "urls": lurl,
                "md_links": lmd_link,
                "underlines": lunderline,
                "raw": block_clean,
            }
        )

    buf_start = 1
    for lineno, line in enumerate(lline, 1):
        stripped = line.strip()
        if lineno == 1 and stripped == "---":
            in_frontmatter = True
            continue
        if in_frontmatter:
            if stripped == "---":
                in_frontmatter = False
            continue
        if stripped.startswith("```"):
            in_code_fence = not in_code_fence
            continue
        if in_code_fence:
            continue
        if not stripped or stripped == "---" or stripped.startswith("<!--"):
            flush_buf(buf_start)
            continue
        if stripped.startswith("![") or stripped.startswith("#") or stripped.startswith("|"):
            flush_buf(buf_start)
            buf_start = lineno
            lbuf.append(stripped)
            flush_buf(buf_start)
            continue
        if "<br>" in stripped.lower() or "<br/>" in stripped.lower() or "<br />" in stripped.lower():
            flush_buf(buf_start)
            for sub_part in re.split(r"<br\s*/?>", stripped, flags=re.IGNORECASE):
                sub_s = sub_part.strip()
                if sub_s:
                    buf_start = lineno
                    lbuf.append(sub_s)
                    flush_buf(buf_start)
            continue
        if not lbuf:
            buf_start = lineno
        lbuf.append(stripped)
    flush_buf(buf_start)
    return lpara


def _extract_para_urls(p_elem: etree._Element, dict_rel_url: dict[str, str]) -> list[str]:
    set_url: set[str] = set()
    for hl in p_elem.iter(f"{W}hyperlink"):
        rid = hl.attrib.get(f"{R}id", "")
        if rid in dict_rel_url:
            set_url.add(dict_rel_url[rid].rstrip(".,;)"))
    state = "outside"
    linstr: list[str] = []
    for r_el in p_elem.iter(f"{W}r"):
        if awtc._is_inside_del(r_el, p_elem):
            continue
        fc = r_el.find(f"{W}fldChar")
        if fc is not None:
            ft = fc.attrib.get(f"{W}fldCharType", "")
            if ft == "begin":
                state = "instr"
                linstr = []
            elif ft in ("separate", "end"):
                if state == "instr":
                    for u in RE_RAW_URL.findall("".join(linstr)):
                        set_url.add(u.strip('"').rstrip(".,;)"))
                state = "outside"
                linstr = []
            continue
        if state == "instr":
            linstr.append("".join(it.text or "" for it in r_el.findall(f"{W}instrText")))
    return sorted(set_url)


def _is_para_highlighted(p_elem: etree._Element) -> bool:
    n_hl = 0
    n_txt = 0
    for r_el in p_elem.iter(f"{W}r"):
        if awtc._is_inside_del(r_el, p_elem):
            continue
        if awtc.get_run_text(r_el).strip():
            n_txt += 1
            rpr = r_el.find(f"{W}rPr")
            if rpr is not None and rpr.find(f"{W}highlight") is not None:
                n_hl += 1
    return n_txt > 0 and (n_hl / n_txt) >= 0.5


def _is_para_closing_red(p_elem: etree._Element) -> bool:
    for r_el in p_elem.iter(f"{W}r"):
        if awtc._is_inside_del(r_el, p_elem):
            continue
        if awtc.get_run_text(r_el).strip():
            rpr = r_el.find(f"{W}rPr")
            if rpr is None:
                return False
            c_el = rpr.find(f"{W}color")
            u_el = rpr.find(f"{W}u")
            if c_el is None or c_el.attrib.get(f"{W}val", "").upper() not in ("FF0000", "D93025"):
                return False
            if u_el is None or u_el.attrib.get(f"{W}val", "").lower() != "single":
                return False
    return True


def _extract_math_only_stream(p_elem: etree._Element) -> str:
    """Extract active text putting MATH_SENTINEL ONLY on OLE/OMML formulas (not HYPERLINK field controls)."""
    lpart: list[str] = []
    in_field_instr = False

    def walk(node: etree._Element) -> None:
        nonlocal in_field_instr
        for ch in node:
            loc = etree.QName(ch).localname
            if loc in (
                "pPr", "del", "moveFrom", "bookmarkStart", "bookmarkEnd",
                "proofErr", "commentRangeStart", "commentRangeEnd", "permStart", "permEnd",
            ):
                continue
            if loc in ("oMath", "oMathPara"):
                lpart.append(MATH_SENTINEL)
                continue
            if loc in ("ins", "moveTo", "hyperlink", "smartTag", "sdt", "sdtContent"):
                walk(ch)
                continue
            if loc == "r":
                fc = ch.find(f"{W}fldChar")
                if fc is not None:
                    ft = fc.attrib.get(f"{W}fldCharType", "")
                    if ft == "begin":
                        in_field_instr = True
                    elif ft in ("separate", "end"):
                        in_field_instr = False
                    continue
                if in_field_instr or ch.find(f"{W}instrText") is not None:
                    continue
                if ch.find(f"{W}commentReference") is not None and not awtc.get_run_text(ch):
                    continue
                if ch.find(f"{W}object") is not None or ch.find(f"{W}pict") is not None:
                    lpart.append(MATH_SENTINEL)
                    continue
                if awtc.is_atomic_run(ch):
                    continue
                txt = awtc.get_run_text(ch)
                if txt:
                    lpart.append(txt)

    walk(p_elem)
    return "".join(lpart)


def extract_docx_paragraphs(path_docx: Path) -> list[dict[str, Any]]:
    """Extract non-empty body paragraphs (skipping image-only and table paragraphs) from .docx."""
    with zipfile.ZipFile(path_docx, "r") as zf:
        root = etree.fromstring(zf.read("word/document.xml"))
        dict_rel_url: dict[str, str] = {}
        if "word/_rels/document.xml.rels" in zf.namelist():
            rels_root = etree.fromstring(zf.read("word/_rels/document.xml.rels"))
            for rel in rels_root:
                tgt = rel.attrib.get("Target", "")
                if tgt.lower().startswith(("http://", "https://")):
                    dict_rel_url[rel.attrib.get("Id", "")] = tgt

    body = root.find(f"{W}body")
    if body is None:
        fail("word/document.xml missing <w:body>.")

    ldocx: list[dict[str, Any]] = []
    for idx, p in enumerate(body.iter(f"{W}p"), 1):
        # Skip table-cell paragraphs so table structure is never disrupted by body text matching
        in_table = any(etree.QName(a).localname == "tbl" for a in p.iterancestors())
        stream, _ = awtc.collect_active_stream(p)
        plain_no_obj = stream.replace(ATOMIC_BARRIER, "").strip()
        if not plain_no_obj or in_table:
            continue
        ldocx.append(
            {
                "para": idx,
                "stream": stream,
                "math_stream": _extract_math_only_stream(p),
                "plain_no_obj": plain_no_obj,
                "urls": _extract_para_urls(p, dict_rel_url),
                "is_highlighted": _is_para_highlighted(p),
                "is_closing_red": _is_para_closing_red(p),
                "elem": p,
            }
        )
    return ldocx


def _compare_key(s: str) -> str:
    t = s.replace(ATOMIC_BARRIER, " ").replace(MATH_SENTINEL, " ")
    t = t.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    t = re.sub(r"\s+", " ", t).strip().lower()
    return t


def align_paragraphs(
    ldocx: list[dict[str, Any]],
    lmd: list[dict[str, Any]],
    min_ratio: float = 0.55,
) -> tuple[list[tuple[dict[str, Any], dict[str, Any], float]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Monotonically align .docx paragraphs to .md paragraphs using similarity scoring."""
    lkey_d = [_compare_key(d["stream"]) for d in ldocx]
    lkey_m = [_compare_key(m["text"]) for m in lmd]

    lpair: list[tuple[dict[str, Any], dict[str, Any], float]] = []
    set_used_m: set[int] = set()
    set_used_d: set[int] = set()
    cursor_m = 0

    for i_d, kd in enumerate(lkey_d):
        best_j = -1
        best_r = 0.0
        # Search forward within a generous window first, then full fallback if needed
        win_end = min(len(lmd), cursor_m + 35)
        for j_m in range(cursor_m, win_end):
            if j_m in set_used_m:
                continue
            km = lkey_m[j_m]
            if kd == km:
                best_j = j_m
                best_r = 1.0
                break
            # Fast length ratio pre-filter
            if min(len(kd), len(km)) / max(len(kd), len(km), 1) < 0.35:
                continue
            r = difflib.SequenceMatcher(None, kd, km).ratio()
            if r > best_r:
                best_r = r
                best_j = j_m
                if best_r >= 0.96:
                    break
        if best_j >= 0 and best_r >= min_ratio:
            lpair.append((ldocx[i_d], lmd[best_j], best_r))
            set_used_d.add(i_d)
            set_used_m.add(best_j)
            cursor_m = best_j + 1

    lunmatched_d = [ldocx[i] for i in range(len(ldocx)) if i not in set_used_d]
    lunmatched_m = [lmd[j] for j in range(len(lmd)) if j not in set_used_m]
    return lpair, lunmatched_d, lunmatched_m


def _is_trivial_typography_only(s1: str, s2: str) -> bool:
    """Return True if two segments differ only in Unicode minus/dash/whitespace normalization."""
    n1 = re.sub(r"\s+", " ", s1.replace("\u2212", "-").replace("\u00A0", " "))
    n2 = re.sub(r"\s+", " ", s2.replace("\u2212", "-").replace("\u00A0", " "))
    return n1 == n2


def _extract_localized_replaces(
    pno: int,
    full_stream: str,
    seg_old: str,
    seg_new: str,
    is_closing_red: bool,
    keep_highlight: bool,
) -> list[dict[str, Any]]:
    """Build minimal localized replace entries (with 2-3 context words) guaranteed to match full_stream."""
    if seg_old == seg_new or _is_trivial_typography_only(seg_old, seg_new):
        return []

    ltok_old = re.findall(r"\S+|\s+", seg_old)
    ltok_new = re.findall(r"\S+|\s+", seg_new)
    sm = difflib.SequenceMatcher(None, ltok_old, ltok_new)

    # Group nearby non-equal opcodes separated by <= 4 tokens into clean localized chunks
    lchunk: list[tuple[int, int, int, int]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if lchunk and (i1 - lchunk[-1][1]) <= 6:
            prev = lchunk[-1]
            lchunk[-1] = (prev[0], i2, prev[2], j2)
        else:
            lchunk.append((i1, i2, j1, j2))

    lentry: list[dict[str, Any]] = []
    for i1, i2, j1, j2 in lchunk:
        # Expand 2-4 tokens left/right for unique unambiguous matching inside full_stream
        pad = 2
        old_sub = ""
        new_sub = ""
        matched_unique = False
        while pad <= 12:
            li1 = max(0, i1 - pad)
            ri2 = min(len(ltok_old), i2 + pad)
            lj1 = max(0, j1 - (i1 - li1))
            rj2 = min(len(ltok_new), j2 + (ri2 - i2))
            old_sub = "".join(ltok_old[li1:ri2])
            new_sub = "".join(ltok_new[lj1:rj2])
            if old_sub.strip() and full_stream.count(old_sub) == 1:
                matched_unique = True
                break
            pad += 2
        if not old_sub.strip() or _is_trivial_typography_only(old_sub, new_sub):
            continue
        if not matched_unique:
            if full_stream.count(seg_old) == 1:
                old_sub, new_sub = seg_old, seg_new
            else:
                continue
        dict_op: dict[str, Any] = {
            "para": pno,
            "old": old_sub,
            "new": new_sub,
        }
        if is_closing_red:
            dict_op["color"] = "FF0000"
            dict_op["keep_highlight"] = False
        elif not keep_highlight:
            dict_op["keep_highlight"] = False
        lentry.append(dict_op)
    return lentry


def _split_collapsed_barriers(s: str, sentinel: str) -> list[str]:
    """Split s on runs of one or more sentinel characters."""
    return re.split(re.escape(sentinel) + "+", s)


def _underline_already_present(p_elem: etree._Element, start_txt: str, end_txt: str) -> bool:
    stream, lspan = awtc.collect_active_stream(p_elem)
    if stream.count(start_txt) != 1:
        return False
    s_pos = stream.index(start_txt)
    e_idx = stream.find(end_txt, s_pos)
    if e_idx < 0:
        return False
    e_pos = e_idx + len(end_txt)
    lhit = [r for s, e, r in lspan if s >= s_pos and e <= e_pos]
    if not lhit:
        return False
    for r in lhit:
        rpr = r.find(f"{W}rPr")
        u_el = rpr.find(f"{W}u") if rpr is not None else None
        if u_el is None or u_el.attrib.get(f"{W}val", "").lower() != "single":
            return False
    return True


def generate_edits_spec(
    path_docx: Path,
    path_md: Path,
    mode: str = "self_review",
    author: str = awtc.DEFAULT_AUTHOR,
    accept_authors: list[str] | None = None,
) -> dict[str, Any]:
    """Compare path_docx and path_md and produce a declarative edits.json spec + _manual_review list."""
    if not path_docx.exists():
        fail(f"Input .docx not found: {path_docx}")
    if not path_md.exists():
        fail(f"Input .md not found: {path_md}")

    ldocx = extract_docx_paragraphs(path_docx)
    lmd = parse_markdown_paragraphs(path_md)
    lpair, lunmatched_d, lunmatched_m = align_paragraphs(ldocx, lmd)

    lreplace: list[dict[str, Any]] = []
    lunderline: list[dict[str, Any]] = []
    lmanual: list[dict[str, Any]] = []

    for d_item, m_item, ratio in lpair:
        pno = d_item["para"]
        stream = d_item["stream"]
        md_txt = m_item["text"]

        # 1. Hyperlink / URL change guard: route to manual_review so complex fields/links are handled cleanly
        if d_item["urls"] != m_item["urls"]:
            lmanual.append(
                {
                    "para": pno,
                    "md_line": m_item["line"],
                    "reason": "hyperlink_url_changed",
                    "docx_urls": d_item["urls"],
                    "md_urls": m_item["urls"],
                    "md_links": m_item["md_links"],
                    "docx_preview": stream.replace(ATOMIC_BARRIER, "<OBJ>")[:200],
                    "md_preview": md_txt.replace(MATH_SENTINEL, "<MATH>")[:200],
                }
            )
            continue

        # 2. Split on OLE/OMML formulas only (ignoring HYPERLINK field controls, while verifying match on raw stream!)
        lseg_d = _split_collapsed_barriers(d_item["math_stream"], MATH_SENTINEL)
        lseg_m = _split_collapsed_barriers(md_txt, MATH_SENTINEL)
        is_red = d_item["is_closing_red"] or m_item["is_closing_red"]
        keep_hl = d_item["is_highlighted"]

        if len(lseg_d) == len(lseg_m):
            for seg_d, seg_m in zip(lseg_d, lseg_m):
                lops = _extract_localized_replaces(pno, stream, seg_d, seg_m, is_red, keep_hl)
                # Ensure no emitted replace spans across a HYPERLINK field barrier (already guaranteed by full_stream.count==1)
                lreplace.extend(lops)
        else:
            # Check if pure non-math text is identical (e.g. a pure scalar became an OLE in VisualTeX)
            if _compare_key(d_item["math_stream"]) == _compare_key(md_txt):
                continue
            lmanual.append(
                {
                    "para": pno,
                    "md_line": m_item["line"],
                    "reason": "ole_or_math_count_mismatch",
                    "docx_segments": len(lseg_d),
                    "md_segments": len(lseg_m),
                    "similarity": round(ratio, 3),
                    "docx_preview": d_item["math_stream"].replace(MATH_SENTINEL, "<OLE>")[:240],
                    "md_preview": md_txt.replace(MATH_SENTINEL, "<MATH>")[:240],
                }
            )

        # 3. Detect key-sentence underlines in MD not yet underlined in DOCX
        for u_txt in m_item["underlines"]:
            lu_seg = [s.strip() for s in _split_collapsed_barriers(u_txt, MATH_SENTINEL) if s.strip()]
            if not lu_seg:
                continue
            ltok_first = lu_seg[0].split()
            ltok_last = lu_seg[-1].split()
            if len(ltok_first) < 2 or len(ltok_last) < 2:
                continue
            start_m = " ".join(ltok_first[: min(5, len(ltok_first))])
            end_m = " ".join(ltok_last[-min(5, len(ltok_last)) :])
            # Verify against projected post-replace stream (or current stream)
            if stream.count(start_m) == 1 and stream.find(end_m, stream.index(start_m)) >= 0:
                if not _underline_already_present(d_item["elem"], start_m, end_m):
                    lunderline.append({"para": pno, "start": start_m, "end": end_m})

    for d_un in lunmatched_d:
        lmanual.append(
            {
                "para": d_un["para"],
                "reason": "unmatched_docx_paragraph",
                "docx_preview": d_un["stream"].replace(ATOMIC_BARRIER, "<OBJ>")[:200],
            }
        )
    for m_un in lunmatched_m:
        lmanual.append(
            {
                "md_line": m_un["line"],
                "reason": "unmatched_md_paragraph",
                "md_preview": m_un["text"].replace(MATH_SENTINEL, "<MATH>")[:200],
            }
        )

    dict_options: dict[str, Any] = {
        "mode": mode,
        "author": author,
        "fix_doi_styles": True,
        "fix_lnnum_schema": True,
    }
    if accept_authors:
        dict_options["accept_authors"] = accept_authors

    dict_spec: dict[str, Any] = {
        "_meta": {
            "source_docx": str(path_docx),
            "source_md": str(path_md),
            "aligned_paragraphs": len(lpair),
            "auto_replace_ops": len(lreplace),
            "auto_underline_ops": len(lunderline),
            "manual_review_items": len(lmanual),
        },
        "options": dict_options,
        "replace": lreplace,
        "underline": lunderline,
        "_manual_review": lmanual,
    }
    return dict_spec


def run_self_test() -> int:
    """Run synthetic end-to-end test: align .md -> edits.json -> apply_word_track_changes -> verify."""
    from docx import Document

    print("================ ▶️ Running built-in self-test for diff_md_to_word_edits.py")
    with tempfile.TemporaryDirectory(prefix="diff-md-word-test-") as tmp:
        path_tmp = Path(tmp)
        path_docx = path_tmp / "baseline.docx"
        path_md = path_tmp / "revised.md"
        path_out = path_tmp / "for_advisor.docx"

        doc = Document()
        p1 = doc.add_paragraph()
        p1.add_run("For all four Au films, the parameter ")
        r_ole = etree.SubElement(p1._p, f"{W}r")
        etree.SubElement(r_ole, f"{W}object")
        p1.add_run(" decreases across the strain range.")
        doc.add_paragraph("These findings clarify the mechanism in Au films.")
        doc.save(str(path_docx))

        path_md.write_text(
            "For the Au films, the parameter $a_{\\parallel,1}$ decreases over the strain range.\n\n"
            "<u>The findings clarify the thermodynamic mechanism in Au films.</u>\n",
            encoding="utf-8",
        )

        dict_spec = generate_edits_spec(path_docx, path_md, mode="for_advisor", author="Jun Pei")
        assert len(dict_spec["replace"]) >= 2, dict_spec
        assert len(dict_spec["_manual_review"]) == 0, dict_spec["_manual_review"]

        dict_stats = awtc.apply_edits_to_docx(
            path_input=path_docx,
            path_output=path_out,
            dict_cfg=dict_spec,
            path_base_dir=path_tmp,
            author="Jun Pei",
            date_iso="2026-12-21T19:00:00Z",
            insert_color=None,
            fix_doi_styles_flag=True,
            fix_lnnum_schema_flag=True,
            enable_track_revisions=True,
            dry_run=False,
        )
        assert dict_stats["ole_before"] == 1 and dict_stats["ole_after"] == 1, dict_stats
        with zipfile.ZipFile(path_out, "r") as zf:
            root_out = etree.fromstring(zf.read("word/document.xml"))
        lpara_out = list(root_out.find(f"{W}body").iter(f"{W}p"))
        s1, _ = awtc.collect_active_stream(lpara_out[0])
        s2, _ = awtc.collect_active_stream(lpara_out[1])
        assert s1 == f"For the Au films, the parameter {ATOMIC_BARRIER} decreases over the strain range.", repr(s1)
        assert s2 == "The findings clarify the thermodynamic mechanism in Au films.", repr(s2)
    print("✅ All diff_md_to_word_edits.py built-in self-test assertions passed.")
    return 0


def parse_args(largv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments using single-dash underscore convention."""
    parser = argparse.ArgumentParser(
        description="Align an authoritative Markdown file against an existing OLE .docx to generate edits.json."
    )
    parser.add_argument("-docx", default="", help="Path to existing MathType-OLE .docx (prev round or advisor baseline).")
    parser.add_argument("-md", default="", help="Path to authoritative revised Markdown file.")
    parser.add_argument("-output", default="", help="Path to write generated edits.json.")
    parser.add_argument(
        "-mode",
        default="self_review",
        choices=["self_review", "for_advisor"],
        help="Target review view preset to embed in options.mode (default: self_review).",
    )
    parser.add_argument("-author", default=awtc.DEFAULT_AUTHOR, help=f"Revision author (default: {awtc.DEFAULT_AUTHOR}).")
    parser.add_argument(
        "-accept_authors",
        default="",
        help="Optional comma-separated authors to accept in options.accept_authors.",
    )
    parser.add_argument("-self_test", action="store_true", help="Run built-in self-test and exit.")
    return parser.parse_args(largv)


def main(largv: list[str] | None = None) -> None:
    """Orchestrate CLI validation and MD->Word edits.json generation."""
    ### check
    args = parse_args(largv)
    if args.self_test:
        raise SystemExit(run_self_test())
    if not args.docx.strip() or not args.md.strip() or not args.output.strip():
        fail("Required: -docx <file.docx> -md <file.md> -output <edits.json> (or pass -self_test).")
    path_docx = Path(args.docx).resolve()
    path_md = Path(args.md).resolve()
    path_out = Path(args.output).resolve()
    ### check to here

    ### prepare
    laccept = [s.strip() for s in args.accept_authors.split(",") if s.strip()] if args.accept_authors.strip() else []
    print(f"================ ▶️ Generating edits.json: {path_md.name} -> {path_docx.name} (mode={args.mode})")
    ### prepare to here

    ### main
    dict_spec = generate_edits_spec(
        path_docx=path_docx,
        path_md=path_md,
        mode=args.mode,
        author=args.author.strip() or awtc.DEFAULT_AUTHOR,
        accept_authors=laccept or None,
    )
    path_out.parent.mkdir(parents=True, exist_ok=True)
    path_out.write_text(json.dumps(dict_spec, ensure_ascii=False, indent=2), encoding="utf-8")

    dict_m = dict_spec["_meta"]
    print(
        f"📊 Summary: aligned={dict_m['aligned_paragraphs']}, "
        f"auto_replace={dict_m['auto_replace_ops']}, "
        f"auto_underline={dict_m['auto_underline_ops']}, "
        f"manual_review={dict_m['manual_review_items']}"
    )
    if dict_spec["_manual_review"]:
        print("⚠️  Items routed to _manual_review (OLE/hyperlink/structural safety):")
        for item in dict_spec["_manual_review"][:15]:
            print(f"   - {item.get('reason')} (para={item.get('para')}, md_line={item.get('md_line')})")
        if len(dict_spec["_manual_review"]) > 15:
            print(f"   ... ({len(dict_spec['_manual_review']) - 15} more in {path_out.name})")
    print(f"🎉 Saved edits JSON: {path_out}")
    ### main to here


# Manual test scenarios (uncomment one to run inside an IDE)
# test_args_self = ["-self_test"]
# test_args_self_review = [
#     "-docx", "Response_Letter_prev_round.docx",
#     "-md", "Response_Letter.md",
#     "-output", "edits_self_review.json",
#     "-mode", "self_review",
# ]
# test_args_for_advisor = [
#     "-docx", "Response_Letter_baseline_after_advisor.docx",
#     "-md", "Response_Letter.md",
#     "-output", "edits_for_advisor.json",
#     "-mode", "for_advisor",
# ]

if __name__ == "__main__":
    main()
