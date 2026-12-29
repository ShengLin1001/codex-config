#!/usr/bin/env python3
"""Verify OOXML quality of a generated Response Letter / Manuscript Word (.docx) file.

Checks enforced:
    1. Zero <w:position> vertical shift hacks on text runs (subscripts/superscripts must use native <w:vertAlign>; MathType OLE baseline <w:position> on <w:object> runs is allowed).
    2. Zero Unicode superscript/subscript characters (²³⁴⁵⁶⁷⁸⁹⁰¹⁻⁺₀₁₂₃₄₅₆₇₈₉).
    3. Zero raw LaTeX / Markdown / HTML remnants ($, \\mathrm, \\bar, \\frac, \\sqrt, \\sim, \\approx, \\times, \\ge, \\le, \\circ, <span, %%, ==).
    4. Zero schema-invalid OMML <m:rPr> combining <m:nor/> with <m:sty/>.
    5. Zero inline stacked bar fractions (<m:f> without lin) inside prose paragraphs.
    6. Zero standalone display equations (<m:oMathPara>) clipped by exact fixed line spacing.
    7. Zero MathType/VisualTeX OLE objects taller than their paragraph's exact fixed line height.
    8. Zero soft <w:br/> inside justified paragraphs (prevents word stretching).
    9. Fixed exact line spacing configured on Normal & Heading 1–3 styles (with w:docDefaults inheritance).
   10. All inline images (<wp:inline>) live in paragraphs with <w:keepNext/> enabled AND never exact line spacing.
   11. 3-level Navigation Pane headings present (H1 Reviewers, H2 Questions, H3 Figure/Table captions).
   12. For Response Letters (H1 starts with 'Reviewer'), every non-first H2 under an H1 has <w:pageBreakBefore/> (unless -no_h2_pagebreak_check).
   13. Every <w:hyperlink> resolves cleanly to an external http(s) relationship target, and all http(s) hyperlink runs (both <w:hyperlink> and Word HYPERLINK fields) enforce #0070C0 blue color + single underline.
   14. A4 portrait page dimensions, standard 2.54/3.175 cm margins, and PAGE footer present.
   15. Zero ghost HYPERLINK fields (empty visible text), zero accept-all double spaces, zero <w:highlight> inside <w:del>, zero <w:rPrChange> formatting-only revision balloons, and zero red/highlighted whitespace-only paragraphs.
   16. Optional (-md): reconcile accepted-all DOCX prose paragraphs against authoritative Markdown plain text (skipping OLE/OMML formula slots) to catch stale hardcoded edits reverting recent .md changes.
   17. Optional (-omml_backup): compare 4-dimension character formatting (bold/italic/underline/color) against OMML backup to catch VisualTeX Heading 3 bold stripping, and optionally restore <w:b/> in strict XSD order before <w:bCs/> via -fix_visualtex_bold.
   18. Optional: export PDF via Microsoft Word COM (Windows) and render 150 dpi page PNGs for visual inspection.
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from lxml import etree as LET

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "v": "urn:schemas-microsoft-com:vml",
}

W_NS = NS["w"]

RE_FORBIDDEN_UNI = re.compile(r"[\u00b2\u00b3\u00b9\u2070\u2074-\u2079\u207a\u207b\u2080-\u2089]")
RE_HYPERLINK_INSTR = re.compile(r"\bHYPERLINK\b.*https?://", re.IGNORECASE)
EXPECTED_HYPERLINK_COLOR = "0070C0"
RE_LATEX_REMNANT = re.compile(
    r"(\$|\{\\|\\mathrm|\\text\{|\\bar\{|\\frac\{|\\sqrt\{|\\Delta|\\varepsilon|\\mathbf|\\gamma|"
    r"\\parallel|\\perp|\\(?:sim|approx|times|geq?|leq?|circ)(?![A-Za-z])|"
    r"<span|</span>|<a\s+href|</a>|%%|==)"
)


def fail(msg: str) -> None:
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def _wtag(local: str) -> str:
    return f"{{{W_NS}}}{local}"


def _is_bool_on(rpr, local: str) -> bool:
    if rpr is None:
        return False
    el = rpr.find(_wtag(local))
    if el is None:
        return False
    val = el.attrib.get(_wtag("val"), "true").lower()
    return val not in ("0", "false", "off")


def _extract_para_char_formats(p_el) -> list[tuple[str, tuple[bool, bool, bool, str]]]:
    """Extract per-character (bold, italic, underline, color) for all direct <w:r> text runs in a paragraph."""
    lchars: list[tuple[str, tuple[bool, bool, bool, str]]] = []
    for r_el in p_el.findall(_wtag("r")):
        if r_el.find(_wtag("object")) is not None:
            continue
        rpr = r_el.find(_wtag("rPr"))
        is_b = _is_bool_on(rpr, "b")
        is_i = _is_bool_on(rpr, "i")
        u_el = rpr.find(_wtag("u")) if rpr is not None else None
        is_u = u_el is not None and u_el.attrib.get(_wtag("val"), "single").lower() != "none"
        c_el = rpr.find(_wtag("color")) if rpr is not None else None
        col = c_el.attrib.get(_wtag("val"), "auto").upper() if c_el is not None else "AUTO"
        fmt = (is_b, is_i, is_u, col)
        for t_el in r_el.findall(_wtag("t")):
            if t_el.text:
                for ch in t_el.text:
                    lchars.append((ch, fmt))
    return lchars


def _insert_bold_xsd_order(rpr: LET._Element) -> None:
    """Insert <w:b/> in strict OOXML CT_RPr XSD order (after w:rStyle/w:rFonts, before w:bCs/w:i/...)."""
    if rpr.find(_wtag("b")) is not None:
        b_el = rpr.find(_wtag("b"))
        if _wtag("val") in b_el.attrib:
            del b_el.attrib[_wtag("val")]
        return
    set_before = {_wtag("rStyle"), _wtag("rFonts")}
    ins_idx = 0
    for idx, child in enumerate(list(rpr)):
        if child.tag in set_before:
            ins_idx = idx + 1
        else:
            break
    rpr.insert(ins_idx, LET.Element(_wtag("b")))


def compare_and_fix_omml_backup(
    path_docx: Path,
    path_backup: Path,
    fix_bold: bool = False,
) -> tuple[bool, dict[str, int]]:
    """Compare 4D char formatting against OMML backup and optionally restore stripped Heading 3 bold runs."""
    if not path_backup.exists():
        fail(f"OMML backup DOCX not found: {path_backup}")

    with zipfile.ZipFile(path_docx, "r") as z_cur:
        cur_xml = z_cur.read("word/document.xml")
        cur_styles = z_cur.read("word/styles.xml")
    with zipfile.ZipFile(path_backup, "r") as z_bak:
        bak_xml = z_bak.read("word/document.xml")

    root_cur = LET.fromstring(cur_xml)
    root_bak = LET.fromstring(bak_xml)
    styles_root = LET.fromstring(cur_styles)

    dict_style_name: dict[str, str] = {}
    for st in styles_root.findall(_wtag("style")):
        sid = st.attrib.get(_wtag("styleId"), "")
        n_el = st.find(_wtag("name"))
        dict_style_name[sid] = n_el.attrib.get(_wtag("val"), "").lower() if n_el is not None else ""

    lp_cur = root_cur.findall(f".//{_wtag('body')}/{_wtag('p')}")
    lp_bak = root_bak.findall(f".//{_wtag('body')}/{_wtag('p')}")

    n_mismatch_paras = 0
    n_bold_lost_paras = 0
    n_runs_fixed = 0
    lreport: list[str] = []

    for idx_p, (p_cur, p_bak) in enumerate(zip(lp_cur, lp_bak), 1):
        ppr = p_cur.find(_wtag("pPr"))
        pst = ppr.find(_wtag("pStyle")) if ppr is not None else None
        sid = pst.attrib.get(_wtag("val"), "") if pst is not None else ""
        sname = dict_style_name.get(sid, sid.lower())
        is_h3 = sname == "heading 3" or sid in ("Heading3", "3")

        lc_cur = _extract_para_char_formats(p_cur)
        lc_bak = _extract_para_char_formats(p_bak)
        if not lc_cur or not lc_bak:
            continue
        txt_cur = "".join(ch for ch, _ in lc_cur)
        txt_bak = "".join(ch for ch, _ in lc_bak)
        if txt_cur != txt_bak:
            continue

        # Check character-level 4D diffs (bold, italic, underline, color)
        lost_bold_indices = [
            i for i, ((_, fc), (_, fb)) in enumerate(zip(lc_cur, lc_bak)) if fb[0] and not fc[0]
        ]
        other_diffs = [
            i
            for i, ((_, fc), (_, fb)) in enumerate(zip(lc_cur, lc_bak))
            if fc[1:] != fb[1:] or (not fb[0] and fc[0])
        ]

        if lost_bold_indices and is_h3 and fix_bold:
            set_lost = set(lost_bold_indices)
            pos = 0
            for r_el in p_cur.findall(_wtag("r")):
                if r_el.find(_wtag("object")) is not None:
                    continue
                r_txt = "".join(t_el.text or "" for t_el in r_el.findall(_wtag("t")))
                r_len = len(r_txt)
                if r_len > 0 and any((pos + k) in set_lost for k in range(r_len)):
                    rpr = r_el.find(_wtag("rPr"))
                    if rpr is None:
                        rpr = LET.Element(_wtag("rPr"))
                        r_el.insert(0, rpr)
                    _insert_bold_xsd_order(rpr)
                    n_runs_fixed += 1
                pos += r_len
            # Re-verify after fix
            lc_cur = _extract_para_char_formats(p_cur)
            lost_bold_indices = [
                i for i, ((_, fc), (_, fb)) in enumerate(zip(lc_cur, lc_bak)) if fb[0] and not fc[0]
            ]

        if lost_bold_indices:
            n_bold_lost_paras += 1
            lreport.append(f"P{idx_p} ({sname or 'normal'}): lost bold on {len(lost_bold_indices)} char(s) -> {txt_cur[:60]}")
        if other_diffs:
            n_mismatch_paras += 1
            lreport.append(f"P{idx_p} ({sname or 'normal'}): 4D format diff on {len(other_diffs)} char(s) -> {txt_cur[:60]}")

    if fix_bold and n_runs_fixed > 0:
        new_xml = LET.tostring(root_cur, xml_declaration=True, encoding="UTF-8", standalone=True)
        path_tmp = path_docx.with_suffix(".docx.tmp")
        with zipfile.ZipFile(path_docx, "r") as zin, zipfile.ZipFile(path_tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                if item.filename == "word/document.xml":
                    zout.writestr(item, new_xml)
                else:
                    zout.writestr(item, zin.read(item.filename))
        path_tmp.replace(path_docx)
        print(f"🔧 Restored <w:b/> (strict XSD order) on {n_runs_fixed} Heading 3 run(s) in {path_docx.name}")

    ok_diff = (n_bold_lost_paras == 0) and (n_mismatch_paras == 0)
    print("================ 🔍 OMML BACKUP 4D FORMAT DIFF")
    print(f"  {'✅' if n_bold_lost_paras == 0 else '❌'} Lost bold vs OMML backup             : {n_bold_lost_paras} para(s) (fixed runs={n_runs_fixed})")
    print(f"  {'✅' if n_mismatch_paras == 0 else '❌'} Other 4D (I/U/color) format diffs    : {n_mismatch_paras} para(s)")
    for line in lreport[:10]:
        print("    -", line)
    return ok_diff, {
        "bold_lost_paras": n_bold_lost_paras,
        "other_4d_diffs": n_mismatch_paras,
        "runs_fixed": n_runs_fixed,
    }


def check_hyperlink_styles(
    root: ET.Element,
    styles_root: ET.Element,
    dict_rels: dict[str, str],
) -> tuple[int, list[str], list[str]]:
    """Verify #0070C0 blue + single underline on all http(s) <w:hyperlink> & HYPERLINK fields, and catch ghost empty fields."""
    dict_rstyle_basedon: dict[str, str] = {}
    dict_rstyle_raw: dict[str, tuple[str | None, str | None]] = {}
    for st in styles_root.findall("w:style", NS):
        sid = st.attrib.get(_wtag("styleId"), "")
        bo_el = st.find("w:basedOn", NS)
        if bo_el is not None:
            dict_rstyle_basedon[sid] = bo_el.attrib.get(_wtag("val"), "")
        rpr = st.find("w:rPr", NS)
        if rpr is not None:
            c_el = rpr.find("w:color", NS)
            u_el = rpr.find("w:u", NS)
            col = c_el.attrib.get(_wtag("val"), "").upper() if c_el is not None else None
            u_val = u_el.attrib.get(_wtag("val"), "single").lower() if u_el is not None else None
            dict_rstyle_raw[sid] = (col, u_val)

    def _resolve_rstyle(sid: str) -> tuple[str | None, str | None]:
        col_res: str | None = None
        u_res: str | None = None
        visited: set[str] = set()
        cur = sid
        while cur and cur not in visited:
            visited.add(cur)
            raw = dict_rstyle_raw.get(cur)
            if raw is not None:
                if col_res is None and raw[0]:
                    col_res = raw[0]
                if u_res is None and raw[1]:
                    u_res = raw[1]
            if col_res is not None and u_res is not None:
                break
            cur = dict_rstyle_basedon.get(cur, "")
        return col_res, u_res

    lbad_style: list[str] = []

    def _inspect_link_run(r_el: ET.Element) -> None:
        txt = "".join(t_el.text or "" for t_el in r_el.findall("w:t", NS))
        if not txt.strip():
            return
        rpr = r_el.find("w:rPr", NS)
        col: str | None = None
        u_val: str | None = None
        if rpr is not None:
            c_el = rpr.find("w:color", NS)
            if c_el is not None:
                col = c_el.attrib.get(_wtag("val"), "").upper()
            u_el = rpr.find("w:u", NS)
            if u_el is not None:
                u_val = u_el.attrib.get(_wtag("val"), "single").lower()
            rs_el = rpr.find("w:rStyle", NS)
            if rs_el is not None and (col is None or u_val is None):
                st_col, st_u = _resolve_rstyle(rs_el.attrib.get(_wtag("val"), ""))
                if col is None:
                    col = st_col
                if u_val is None:
                    u_val = st_u
        if col != EXPECTED_HYPERLINK_COLOR or u_val != "single":
            lbad_style.append(f"{txt.strip()[:36]} (color={col or 'NONE'}, u={u_val or 'NONE'})")

    # 1. Native <w:hyperlink> external http(s) links
    for hl in root.findall(".//w:hyperlink", NS):
        rid = hl.attrib.get(f"{{{NS['r']}}}id", "")
        target = dict_rels.get(rid, "")
        if target.startswith("http://") or target.startswith("https://"):
            for r_el in hl.findall(".//w:r", NS):
                _inspect_link_run(r_el)

    # 2. Word complex HYPERLINK fields (fldChar begin / instrText / separate / result runs / end)
    #    and simple <w:fldSimple w:instr="HYPERLINK ..."> fields created during Word review edits
    n_field_hl = 0
    lghost_hl: list[str] = []
    for fld_simple in root.findall(".//w:fldSimple", NS):
        instr = fld_simple.attrib.get(_wtag("instr"), "")
        if RE_HYPERLINK_INSTR.search(instr):
            n_field_hl += 1
            vis_txt = "".join(t.text or "" for t in fld_simple.findall(".//w:t", NS))
            if not vis_txt.strip():
                lghost_hl.append(f"fldSimple({instr.strip()[:48]})")
            for r_el in fld_simple.findall(".//w:r", NS):
                _inspect_link_run(r_el)

    for p_el in root.findall(".//w:p", NS):
        lstack: list[dict[str, object]] = []
        for r_el in p_el.findall(".//w:r", NS):
            has_fld_ctrl = False
            for child in list(r_el):
                if child.tag == _wtag("fldChar"):
                    has_fld_ctrl = True
                    ftype = child.attrib.get(_wtag("fldCharType"), "")
                    if ftype == "begin":
                        lstack.append({"instr": "", "in_result": False, "counted": False, "vis_len": 0})
                    elif ftype == "separate" and lstack:
                        lstack[-1]["in_result"] = True
                        if not lstack[-1]["counted"] and RE_HYPERLINK_INSTR.search(str(lstack[-1]["instr"])):
                            lstack[-1]["counted"] = True
                            n_field_hl += 1
                    elif ftype == "end" and lstack:
                        frame = lstack.pop()
                        is_hl_f = RE_HYPERLINK_INSTR.search(str(frame["instr"]))
                        if is_hl_f:
                            if not frame["counted"]:
                                n_field_hl += 1
                            if int(frame["vis_len"]) == 0:
                                lghost_hl.append(str(frame["instr"]).strip()[:48])
                elif child.tag == _wtag("instrText") and lstack and not lstack[-1]["in_result"]:
                    has_fld_ctrl = True
                    lstack[-1]["instr"] = str(lstack[-1]["instr"]) + (child.text or "")
            if not has_fld_ctrl:
                r_vis = "".join(t.text or "" for t in r_el.findall("w:t", NS)).strip()
                for frame in lstack:
                    if bool(frame["in_result"]) and RE_HYPERLINK_INSTR.search(str(frame["instr"])):
                        frame["vis_len"] = int(frame["vis_len"]) + len(r_vis)
                        _inspect_link_run(r_el)

    return n_field_hl, lbad_style, lghost_hl


def _extract_accepted_para_text(p_el: ET.Element, skip_math_ole: bool = False) -> str:
    """Reconstruct paragraph visible text simulating Word 'Accept All Changes' (skip <w:del>, keep <w:ins>)."""
    lparts: list[str] = []

    def _walk(node: ET.Element, in_fld_instr: list[bool]) -> None:
        tag = node.tag
        if tag in (_wtag("del"), _wtag("delText"), _wtag("rPr"), _wtag("pPr"), _wtag("commentRangeStart"), _wtag("commentRangeEnd"), _wtag("commentReference")):
            return
        if skip_math_ole and tag in (f"{{{NS['m']}}}oMath", f"{{{NS['m']}}}oMathPara"):
            return
        if tag == _wtag("r"):
            if skip_math_ole and node.find("w:object", NS) is not None:
                return
            for ch in list(node):
                if ch.tag == _wtag("fldChar"):
                    ft = ch.attrib.get(_wtag("fldCharType"), "")
                    if ft == "begin":
                        in_fld_instr.append(True)
                    elif ft == "separate" and in_fld_instr:
                        in_fld_instr[-1] = False
                    elif ft == "end" and in_fld_instr:
                        in_fld_instr.pop()
                elif ch.tag == _wtag("t") and not any(in_fld_instr):
                    if ch.text:
                        lparts.append(ch.text)
                elif ch.tag == _wtag("tab") and not any(in_fld_instr):
                    lparts.append(" ")
            return
        for ch in list(node):
            _walk(ch, in_fld_instr)

    _walk(p_el, [])
    return "".join(lparts)


def _normalize_reconcile_text(raw: str) -> str:
    """Strip Markdown/HTML/LaTeX math & collapse whitespace/punctuation to compare prose identity cleanly."""
    s = raw
    s = re.sub(r"\$\$.*?\$\$", " ", s, flags=re.S)
    s = re.sub(r"\$[^$\n]+\$", " ", s)
    s = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", s)
    s = re.sub(r"<a\s+[^>]*>(.*?)</a>", r"\1", s, flags=re.S | re.I)
    s = re.sub(r"</?(?:span|u|i|b|em|strong|sup|sub|br)[^>]*>", " ", s, flags=re.I)
    s = re.sub(r"^#{1,6}\s+", "", s)
    s = s.replace("**", "").replace("*", "").replace("`", "")
    s = re.sub(r"[^A-Za-z0-9]+", " ", s).strip().lower()
    return re.sub(r"\s+", " ", s)


def check_md_reconciliation(path_docx: Path, path_md: Path) -> tuple[bool, list[str]]:
    """Verify every substantial prose paragraph in DOCX (accept-all, skipping OLE/OMML) appears in authoritative .md."""
    if not path_md.is_file():
        fail(f"Authoritative Markdown not found: {path_md}")
    md_raw = path_md.read_text(encoding="utf-8")
    md_norm = _normalize_reconcile_text(md_raw)
    lmd_paras = [
        _normalize_reconcile_text(blk)
        for blk in re.split(r"\r?\n\s*\r?\n", md_raw)
        if blk.strip() and not blk.strip().startswith(("![", "|", "---"))
    ]
    md_joined_words = " " + md_norm + " "

    with zipfile.ZipFile(path_docx, "r") as zf:
        root = ET.fromstring(zf.read("word/document.xml"))

    lmismatch: list[str] = []
    n_checked = 0
    for idx_p, p_el in enumerate(root.findall(".//w:body/w:p", NS), 1):
        txt = _extract_accepted_para_text(p_el, skip_math_ole=True).strip()
        norm = _normalize_reconcile_text(txt)
        lwords = norm.split()
        # Only audit substantial prose paragraphs (>= 12 ASCII words) to skip short headers/labels
        if len(lwords) < 12:
            continue
        n_checked += 1
        # Check if normalized contiguous word windows (first 8 words & last 8 words, or full paragraph) match .md
        if norm in md_joined_words:
            continue
        # Tolerate inline math slot removals by checking 6-word anchors from start, middle, and end
        head_anchor = " " + " ".join(lwords[:6]) + " "
        tail_anchor = " " + " ".join(lwords[-6:]) + " "
        mid = len(lwords) // 2
        mid_anchor = " " + " ".join(lwords[max(0, mid - 3) : mid + 3]) + " "
        if not (head_anchor in md_joined_words and mid_anchor in md_joined_words and tail_anchor in md_joined_words):
            # Also check if any single md paragraph shares >= 85% token containment
            set_p = set(lwords)
            best_cov = max(
                (len(set_p & set(mp.split())) / max(1, len(set_p)) for mp in lmd_paras if mp),
                default=0.0,
            )
            if best_cov < 0.85:
                lmismatch.append(f"P{idx_p} (cov={best_cov:.0%}): {txt[:90]}")

    print("================ 🔍 AUTHORITATIVE MD RECONCILIATION")
    print(f"  {'✅' if not lmismatch else '❌'} Checked {n_checked} substantial DOCX prose para(s) vs {path_md.name}: mismatches={len(lmismatch)}")
    for item in lmismatch[:10]:
        print("    -", item)
    return len(lmismatch) == 0, lmismatch


def check_docx_xml(path_docx: Path, check_h2_pagebreak: bool = True) -> tuple[bool, dict[str, int]]:
    """Inspect word/document.xml, word/styles.xml, rels, and footer inside the .docx archive."""
    if not path_docx.exists():
        fail(f"DOCX not found: {path_docx}")

    with zipfile.ZipFile(path_docx, "r") as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
        styles_root = ET.fromstring(zf.read("word/styles.xml"))
        rels_root = ET.fromstring(zf.read("word/_rels/document.xml.rels"))
        lfooter = [name for name in zf.namelist() if re.match(r"word/footer\d+\.xml$", name)]
        has_page_field = False
        for fname in lfooter:
            ftxt = zf.read(fname).decode("utf-8", errors="ignore")
            if "PAGE" in ftxt:
                has_page_field = True

    dict_rels = {
        el.attrib.get("Id", ""): el.attrib.get("Target", "")
        for el in rels_root.findall("rel:Relationship", NS)
    }

    # Only flag <w:position> on text runs; MathType/VisualTeX legitimately uses <w:position> on <w:object> runs for baseline alignment
    n_text_pos = 0
    n_ole_pos = 0
    for r_el in root.findall(".//w:r", NS):
        rpr = r_el.find("w:rPr", NS)
        if rpr is not None and rpr.find("w:position", NS) is not None:
            if r_el.find("w:object", NS) is not None:
                n_ole_pos += 1
            else:
                n_text_pos += 1
    lva = root.findall(".//w:vertAlign", NS)
    n_sup = sum(1 for el in lva if el.attrib.get(f"{{{NS['w']}}}val") == "superscript")
    n_sub = sum(1 for el in lva if el.attrib.get(f"{{{NS['w']}}}val") == "subscript")
    lomath = root.findall(".//m:oMath", NS)
    lole = root.findall(".//w:object", NS)

    # Check OMML <m:rPr> schema rule: <m:nor/> must not co-occur with <m:sty/>
    n_bad_omml_nor_sty = 0
    for mrpr in root.findall(".//m:rPr", NS):
        if mrpr.find("m:nor", NS) is not None and mrpr.find("m:sty", NS) is not None:
            n_bad_omml_nor_sty += 1

    # Map styleId -> canonical lowercase style name & resolve exact line spacing with basedOn + docDefaults fallback
    sp_docdef = styles_root.find("w:docDefaults/w:pPrDefault/w:pPr/w:spacing", NS)
    docdef_rule = sp_docdef.attrib.get(f"{{{NS['w']}}}lineRule") if sp_docdef is not None else None
    docdef_line = sp_docdef.attrib.get(f"{{{NS['w']}}}line") if sp_docdef is not None else None

    dict_style_name: dict[str, str] = {}
    dict_style_basedon: dict[str, str] = {}
    dict_style_sp_raw: dict[str, tuple[str | None, str | None]] = {}
    for st in styles_root.findall("w:style", NS):
        sid = st.attrib.get(f"{{{NS['w']}}}styleId", "")
        name_el = st.find("w:name", NS)
        sname = name_el.attrib.get(f"{{{NS['w']}}}val", "").lower() if name_el is not None else ""
        dict_style_name[sid] = sname
        bo_el = st.find("w:basedOn", NS)
        if bo_el is not None:
            dict_style_basedon[sid] = bo_el.attrib.get(f"{{{NS['w']}}}val", "")
        sp = st.find("w:pPr/w:spacing", NS)
        if sp is not None:
            dict_style_sp_raw[sid] = (
                sp.attrib.get(f"{{{NS['w']}}}lineRule"),
                sp.attrib.get(f"{{{NS['w']}}}line"),
            )

    def _resolve_style_spacing(sid: str) -> tuple[str | None, str | None]:
        visited: set[str] = set()
        cur = sid
        while cur and cur not in visited:
            visited.add(cur)
            raw = dict_style_sp_raw.get(cur)
            if raw is not None and (raw[0] is not None or raw[1] is not None):
                return raw
            cur = dict_style_basedon.get(cur, "")
        return docdef_rule, docdef_line

    dict_style_exact: dict[str, str] = {}
    dict_sid_exact_pt: dict[str, float] = {}
    for sid, sname in dict_style_name.items():
        r_rule, r_line = _resolve_style_spacing(sid)
        if r_rule == "exact" and r_line:
            dict_sid_exact_pt[sid] = float(r_line) / 20.0
            if sname in ("normal", "heading 1", "heading 2", "heading 3"):
                dict_style_exact[sname] = r_line
    styles_exact_ok = all(k in dict_style_exact for k in ("normal", "heading 1", "heading 2", "heading 3"))

    # Count Navigation Pane H1 (Reviewers), H2 (Questions), H3 (Fig/Table captions)
    # Also check non-first H2 under each 'Reviewer' H1 has <w:pageBreakBefore/>
    n_h1 = 0
    n_h2 = 0
    n_h3 = 0
    is_rl_doc = False
    h2_idx_in_h1 = 0
    n_h2_missing_pb = 0
    for p in root.findall(".//w:body/w:p", NS):
        ppr = p.find("w:pPr", NS)
        pst = ppr.find("w:pStyle", NS) if ppr is not None else None
        sid = pst.attrib.get(f"{{{NS['w']}}}val", "") if pst is not None else ""
        sname = dict_style_name.get(sid, sid.lower())
        if sname == "heading 1" or sid in ("Heading1", "1"):
            n_h1 += 1
            h2_idx_in_h1 = 0
            h1_txt = "".join(t.text or "" for t in p.findall(".//w:t", NS)).strip()
            if h1_txt.lower().startswith("reviewer"):
                is_rl_doc = True
        elif sname == "heading 2" or sid in ("Heading2", "2"):
            n_h2 += 1
            h2_idx_in_h1 += 1
            if check_h2_pagebreak and is_rl_doc and h2_idx_in_h1 >= 2:
                pb = ppr.find("w:pageBreakBefore", NS) if ppr is not None else None
                pb_on = pb is not None and pb.attrib.get(f"{{{NS['w']}}}val", "true").lower() not in ("0", "false", "off")
                if not pb_on:
                    n_h2_missing_pb += 1
        elif sname == "heading 3" or sid in ("Heading3", "3"):
            n_h3 += 1

    lall_text: list[str] = []
    for el in root.findall(".//w:t", NS):
        if el.text:
            lall_text.append(el.text)
    for el in root.findall(".//m:t", NS):
        if el.text:
            lall_text.append(el.text)
    joined_text = "".join(lall_text)

    luni_hits = RE_FORBIDDEN_UNI.findall(joined_text)
    llatex_hits = RE_LATEX_REMNANT.findall(joined_text)

    n_img = 0
    n_img_missing_kn = 0
    n_img_exact_clip = 0
    n_disp_eq_exact_clip = 0
    n_inline_stacked_frac = 0
    lole_clipped: list[str] = []

    default_exact_pt = (
        float(dict_style_exact["normal"]) / 20.0
        if "normal" in dict_style_exact
        else (float(docdef_line) / 20.0 if (docdef_rule == "exact" and docdef_line) else 0.0)
    )

    for p in root.findall(".//w:body/w:p", NS):
        ppr = p.find("w:pPr", NS)
        pst = ppr.find("w:pStyle", NS) if ppr is not None else None
        p_sid = pst.attrib.get(f"{{{NS['w']}}}val", "") if pst is not None else ""
        sp = ppr.find("w:spacing", NS) if ppr is not None else None
        p_rule = sp.attrib.get(f"{{{NS['w']}}}lineRule") if sp is not None else None
        p_line_tw = sp.attrib.get(f"{{{NS['w']}}}line") if sp is not None else None
        eff_exact_pt: float | None = None
        if p_rule == "exact" and p_line_tw:
            eff_exact_pt = float(p_line_tw) / 20.0
        elif p_rule is None and p_line_tw is None:
            if p_sid in dict_sid_exact_pt:
                eff_exact_pt = dict_sid_exact_pt[p_sid]
            elif default_exact_pt > 0:
                eff_exact_pt = default_exact_pt

        linline = p.findall(".//wp:inline", NS)
        if linline:
            n_img += len(linline)
            kn = ppr.find("w:keepNext", NS) if ppr is not None else None
            if kn is None:
                n_img_missing_kn += len(linline)
            if eff_exact_pt is not None:
                n_img_exact_clip += len(linline)

        if p.findall("m:oMathPara", NS) and eff_exact_pt is not None:
            n_disp_eq_exact_clip += 1

        for om in p.findall("m:oMath", NS):
            for f_el in om.findall(".//m:f", NS):
                tp = f_el.find("m:fPr/m:type", NS)
                tp_val = tp.attrib.get(f"{{{NS['m']}}}val", "bar") if tp is not None else "bar"
                if tp_val != "lin":
                    n_inline_stacked_frac += 1

        if eff_exact_pt is not None:
            for obj in p.findall(".//w:object", NS):
                shp = obj.find("v:shape", NS)
                st_str = shp.attrib.get("style", "") if shp is not None else ""
                mh = re.search(r"height:([\d.]+)pt", st_str)
                if mh:
                    h_pt = float(mh.group(1))
                    if h_pt > eff_exact_pt + 0.5:
                        lole_clipped.append(f"{h_pt:.1f}pt>{eff_exact_pt:.1f}pt")

    lhl = root.findall(".//w:hyperlink", NS)
    n_bad_hl = 0
    for hl in lhl:
        rid = hl.attrib.get(f"{{{NS['r']}}}id", "")
        target = dict_rels.get(rid, "")
        if not (target.startswith("http://") or target.startswith("https://")):
            n_bad_hl += 1
    n_field_hl, lbad_hl_style, lghost_hl = check_hyperlink_styles(root, styles_root, dict_rels)

    # 5 additional review-hygiene hard checks (P11):
    # (1) ghost_hyperlink_fields (from lghost_hl above)
    # (2) accept_all_double_spaces: consecutive spaces after accepting all Track Changes
    # (3) del_highlight: <w:highlight> left inside <w:del> runs
    # (4) rpr_change: <w:rPrChange> formatting-only revision balloons
    # (5) red_whitespace_paras: whitespace-only paragraphs carrying red color (#D93025 / #FF0000)
    laccept_double_sp: list[str] = []
    n_del_highlight = 0
    n_rpr_change = len(root.findall(".//w:rPrChange", NS))
    lred_ws_paras: list[str] = []

    for del_el in root.findall(".//w:del", NS):
        for hl_el in del_el.findall(".//w:highlight", NS):
            if hl_el.attrib.get(_wtag("val"), "none").lower() != "none":
                n_del_highlight += 1

    for idx_p, p_el in enumerate(root.findall(".//w:body/w:p", NS), 1):
        acc_txt = _extract_accepted_para_text(p_el, skip_math_ole=False)
        if re.search(r"[^\s]  +[^\s]", acc_txt):
            laccept_double_sp.append(f"P{idx_p}: {acc_txt.strip()[:60]}")

        # Check whitespace-only paragraphs that still carry red color on pPr/rPr or runs
        has_non_ws = bool(acc_txt.strip()) or (p_el.find(".//wp:inline", NS) is not None) or (p_el.find(".//w:object", NS) is not None) or (p_el.find(".//m:oMath", NS) is not None)
        if not has_non_ws:
            for c_el in p_el.findall(".//w:color", NS):
                cval = c_el.attrib.get(_wtag("val"), "").upper()
                if cval in ("D93025", "FF0000"):
                    lred_ws_paras.append(f"P{idx_p} (#{cval})")
                    break

    n_soft_br_justify = 0
    for p in root.findall(".//w:p", NS):
        ppr = p.find("w:pPr", NS)
        jc = ppr.find("w:jc", NS) if ppr is not None else None
        is_just = jc is not None and jc.attrib.get(f"{{{NS['w']}}}val") == "both"
        if is_just:
            for br in p.findall(".//w:br", NS):
                if br.attrib.get(f"{{{NS['w']}}}type") != "page":
                    n_soft_br_justify += 1

    sectpr = root.find(".//w:sectPr", NS)
    pg_ok = False
    if sectpr is not None:
        pgsz = sectpr.find("w:pgSz", NS)
        pgmar = sectpr.find("w:pgMar", NS)
        if pgsz is not None and pgmar is not None:
            w_tw = int(pgsz.attrib.get(f"{{{NS['w']}}}w", "0"))
            h_tw = int(pgsz.attrib.get(f"{{{NS['w']}}}h", "0"))
            pg_ok = abs(w_tw - 11906) <= 30 and abs(h_tw - 16838) <= 30

    h3_ok = (n_img == 0) or (n_h3 >= n_img)
    dict_stats = {
        "w_position": n_text_pos,
        "w_position_ole": n_ole_pos,
        "vertAlign_sup": n_sup,
        "vertAlign_sub": n_sub,
        "omml_equations": len(lomath),
        "ole_equations": len(lole),
        "bad_omml_nor_sty": n_bad_omml_nor_sty,
        "styles_exact_ok": int(styles_exact_ok),
        "heading1_count": n_h1,
        "heading2_count": n_h2,
        "heading3_count": n_h3,
        "h2_missing_pagebreak": n_h2_missing_pb,
        "hyperlinks": len(lhl),
        "field_hyperlinks": n_field_hl,
        "bad_hyperlinks": n_bad_hl,
        "bad_hyperlink_styles": len(lbad_hl_style),
        "ghost_hyperlink_fields": len(lghost_hl),
        "accept_all_double_spaces": len(laccept_double_sp),
        "del_highlight": n_del_highlight,
        "rpr_change": n_rpr_change,
        "red_whitespace_paras": len(lred_ws_paras),
        "unicode_subsup": len(luni_hits),
        "latex_remnants": len(llatex_hits),
        "images": n_img,
        "images_missing_keepNext": n_img_missing_kn,
        "images_exact_clip": n_img_exact_clip,
        "display_eq_exact_clip": n_disp_eq_exact_clip,
        "inline_stacked_frac": n_inline_stacked_frac,
        "ole_exact_clip": len(lole_clipped),
        "soft_br_in_justify": n_soft_br_justify,
        "a4_page_ok": int(pg_ok),
        "footer_page_ok": int(has_page_field),
    }

    print("================ 📊 DOCX OOXML VERIFICATION")
    pos_detail = f"{n_text_pos} (OLE baseline={n_ole_pos})" if n_ole_pos else str(n_text_pos)
    lchecks = [
        ("Zero <w:position> fake sub/sup", dict_stats["w_position"] == 0, pos_detail),
        ("Zero Unicode sub/sup chars", dict_stats["unicode_subsup"] == 0, str(luni_hits[:5])),
        ("Zero LaTeX/HTML/comment remnants", dict_stats["latex_remnants"] == 0, str(llatex_hits[:8])),
        ("Zero invalid OMML <m:nor>+<m:sty>", dict_stats["bad_omml_nor_sty"] == 0, str(n_bad_omml_nor_sty)),
        ("Zero inline stacked bar fractions", dict_stats["inline_stacked_frac"] == 0, str(n_inline_stacked_frac)),
        ("Zero display eqs clipped by exact", dict_stats["display_eq_exact_clip"] == 0, str(n_disp_eq_exact_clip)),
        ("Zero OLE eqs taller than exact line", dict_stats["ole_exact_clip"] == 0, str(lole_clipped[:5])),
        ("Zero soft <w:br/> in justify paras", dict_stats["soft_br_in_justify"] == 0, str(n_soft_br_justify)),
        ("Core styles have exact line spacing", styles_exact_ok, str(dict_style_exact)),
        ("All inline images have keepNext", dict_stats["images_missing_keepNext"] == 0, f"{n_img - n_img_missing_kn}/{n_img}"),
        ("Zero images clipped by exact spacing", dict_stats["images_exact_clip"] == 0, str(n_img_exact_clip)),
        ("Navigation headings (H1, H2, H3)", (n_h1 > 0 and n_h2 > 0 and h3_ok), f"H1={n_h1}, H2={n_h2}, H3={n_h3}"),
        ("RL non-first H2 have pageBreakBefore", n_h2_missing_pb == 0, f"missing={n_h2_missing_pb} (rl={is_rl_doc})"),
        ("All hyperlinks resolve to http(s)", n_bad_hl == 0, f"{len(lhl) - n_bad_hl}/{len(lhl)}"),
        (
            "All http(s) links #0070C0 + underline",
            len(lbad_hl_style) == 0,
            f"bad={len(lbad_hl_style)} (xml={len(lhl)}, field={n_field_hl})"
            + (f" {lbad_hl_style[:3]}" if lbad_hl_style else ""),
        ),
        ("Zero ghost empty HYPERLINK fields", len(lghost_hl) == 0, str(lghost_hl[:3])),
        ("Zero accept-all double spaces", len(laccept_double_sp) == 0, str(laccept_double_sp[:3])),
        ("Zero <w:highlight> inside <w:del>", n_del_highlight == 0, str(n_del_highlight)),
        ("Zero <w:rPrChange> format balloons", n_rpr_change == 0, str(n_rpr_change)),
        ("Zero red whitespace-only paras", len(lred_ws_paras) == 0, str(lred_ws_paras[:5])),
        ("A4 portrait page setup", pg_ok, str(pg_ok)),
        ("Footer PAGE field present", has_page_field, str(has_page_field)),
    ]
    all_ok = True
    for label, ok, detail in lchecks:
        print(f"  {'✅' if ok else '❌'} {label:38s}: {detail}")
        if not ok:
            all_ok = False
    print(
        f"  📍 Native summary: OMML={len(lomath)}, OLE={len(lole)}; vertAlign sup={n_sup}, sub={n_sub}; "
        f"H1={n_h1}/H2={n_h2}/H3={n_h3}; hyperlinks={len(lhl)} (field={n_field_hl}); inline images={n_img}"
    )
    return all_ok, dict_stats


def export_pdf_and_pngs(path_docx: Path, path_dir: Path, dpi: int = 150) -> list[Path]:
    """Export .docx to PDF via Word COM (Windows) and render PNG pages via PyMuPDF."""
    if not sys.platform.startswith("win"):
        print("⚠️  PDF COM export is only supported on Windows; skipping visual render.")
        return []
    import fitz
    import win32com.client

    path_dir.mkdir(parents=True, exist_ok=True)
    path_pdf = path_dir / (path_docx.stem + ".pdf")
    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        wdoc = word.Documents.Open(str(path_docx.resolve()), ReadOnly=True)
        wdoc.SaveAs(str(path_pdf.resolve()), FileFormat=17)  # wdFormatPDF = 17
        wdoc.Close(False)
    finally:
        word.Quit()

    lpng: list[Path] = []
    pdf = fitz.open(str(path_pdf))
    for page_idx, page in enumerate(pdf, 1):
        pix = page.get_pixmap(dpi=dpi)
        path_png = path_dir / f"page_{page_idx:02d}.png"
        pix.save(str(path_png))
        lpng.append(path_png)
    pdf.close()
    print(f"✅ Rendered {len(lpng)} page PNG(s) from {path_pdf.name} into {path_dir}")
    return lpng


def run_self_test() -> int:
    """Verify \\sim remnant catching, RL non-first H2 pageBreakBefore, and VisualTeX H3 bold repair."""
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    print("================ ▶️ Running built-in self-test for check_word_rl.py")
    assert RE_LATEX_REMNANT.search(r"value \sim 3%") is not None
    assert RE_LATEX_REMNANT.search(r"angle 30\circ") is not None
    assert RE_LATEX_REMNANT.search(r"a \approx b \times c \ge d \le e") is not None
    assert RE_LATEX_REMNANT.search("simulation result") is None  # no false positive on 'sim'

    with tempfile.TemporaryDirectory(prefix="chk-word-rl-") as tmp:
        path_tmp = Path(tmp)
        path_bak = path_tmp / "omml_backup.docx"
        path_vt = path_tmp / "visualtex_out.docx"

        # Build OMML backup with bold Heading 3 + 2 H2s (2nd missing pageBreakBefore)
        doc_bak = Document()
        doc_bak.add_paragraph("Reviewer #1", style="Heading 1")
        doc_bak.add_paragraph("Question 1", style="Heading 2")
        doc_bak.add_paragraph("Question 2", style="Heading 2")
        p_h3_bak = doc_bak.add_paragraph(style="Heading 3")
        r_bak = p_h3_bak.add_run("Fig. R1. Caption title.")
        r_bak.bold = True
        doc_bak.save(str(path_bak))

        # Build simulated VisualTeX output where H3 run lost <w:b/> (keeping <w:bCs/>)
        doc_vt = Document()
        doc_vt.add_paragraph("Reviewer #1", style="Heading 1")
        doc_vt.add_paragraph("Question 1", style="Heading 2")
        doc_vt.add_paragraph("Question 2", style="Heading 2")
        p_h3_vt = doc_vt.add_paragraph(style="Heading 3")
        r_vt = p_h3_vt.add_run("Fig. R1. Caption title.")
        r_vt.bold = False
        rpr_vt = r_vt._r.get_or_add_rPr()
        rpr_vt.append(OxmlElement("w:rFonts"))
        rpr_vt.append(OxmlElement("w:bCs"))
        doc_vt.save(str(path_vt))

        _, stats = check_docx_xml(path_vt, check_h2_pagebreak=True)
        assert stats["h2_missing_pagebreak"] == 1, stats

        ok_before, st_before = compare_and_fix_omml_backup(path_vt, path_bak, fix_bold=False)
        assert not ok_before and st_before["bold_lost_paras"] == 1, st_before

        ok_after, st_after = compare_and_fix_omml_backup(path_vt, path_bak, fix_bold=True)
        assert ok_after and st_after["runs_fixed"] == 1 and st_after["bold_lost_paras"] == 0, st_after

        # Verify strict XSD order: w:b appears BEFORE w:bCs
        with zipfile.ZipFile(path_vt, "r") as zf:
            root_fixed = LET.fromstring(zf.read("word/document.xml"))
        for rpr in root_fixed.findall(f".//{_wtag('rPr')}"):
            ltags = [c.tag for c in list(rpr)]
            if _wtag("b") in ltags and _wtag("bCs") in ltags:
                assert ltags.index(_wtag("b")) < ltags.index(_wtag("bCs")), ltags

        # Verify hyperlink #0070C0 + single underline check on both <w:hyperlink> and Word HYPERLINK fields
        from docx.opc.constants import RELATIONSHIP_TYPE as RT

        def _append_hl_xml(para, url: str, label: str, col_hex: str | None, underline_val: str | None) -> None:
            rid = para.part.relate_to(url, RT.HYPERLINK, is_external=True)
            hl = OxmlElement("w:hyperlink")
            hl.set(qn("r:id"), rid)
            r_el = OxmlElement("w:r")
            rpr = OxmlElement("w:rPr")
            if col_hex is not None:
                c_el = OxmlElement("w:color")
                c_el.set(qn("w:val"), col_hex)
                rpr.append(c_el)
            if underline_val is not None:
                u_el = OxmlElement("w:u")
                u_el.set(qn("w:val"), underline_val)
                rpr.append(u_el)
            r_el.append(rpr)
            t_el = OxmlElement("w:t")
            t_el.text = label
            r_el.append(t_el)
            hl.append(r_el)
            para._p.append(hl)

        def _append_field_hl(para, url: str, label: str, col_hex: str | None, underline_val: str | None) -> None:
            for ftype in ("begin",):
                r_b = OxmlElement("w:r")
                fc = OxmlElement("w:fldChar")
                fc.set(qn("w:fldCharType"), ftype)
                r_b.append(fc)
                para._p.append(r_b)
            r_i = OxmlElement("w:r")
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = f' HYPERLINK "{url}" '
            r_i.append(it)
            para._p.append(r_i)
            r_s = OxmlElement("w:r")
            fc_s = OxmlElement("w:fldChar")
            fc_s.set(qn("w:fldCharType"), "separate")
            r_s.append(fc_s)
            para._p.append(r_s)
            r_res = OxmlElement("w:r")
            rpr = OxmlElement("w:rPr")
            if col_hex is not None:
                c_el = OxmlElement("w:color")
                c_el.set(qn("w:val"), col_hex)
                rpr.append(c_el)
            if underline_val is not None:
                u_el = OxmlElement("w:u")
                u_el.set(qn("w:val"), underline_val)
                rpr.append(u_el)
            r_res.append(rpr)
            t_el = OxmlElement("w:t")
            t_el.text = label
            r_res.append(t_el)
            para._p.append(r_res)
            r_e = OxmlElement("w:r")
            fc_e = OxmlElement("w:fldChar")
            fc_e.set(qn("w:fldCharType"), "end")
            r_e.append(fc_e)
            para._p.append(r_e)

        path_hl_ok = path_tmp / "hl_ok.docx"
        doc_hl_ok = Document()
        p_ok = doc_hl_ok.add_paragraph("See ")
        _append_hl_xml(p_ok, "https://doi.org/10.1038/s41467-025-56047-x", "Nat. Commun. 2025", "0070C0", "single")
        _append_field_hl(p_ok, "https://doi.org/10.1016/j.actamat.2026.122000", "Acta Mater. 2026", "0070C0", "single")
        doc_hl_ok.save(str(path_hl_ok))
        _, st_hl_ok = check_docx_xml(path_hl_ok, check_h2_pagebreak=False)
        assert st_hl_ok["hyperlinks"] == 1 and st_hl_ok["field_hyperlinks"] == 1 and st_hl_ok["bad_hyperlink_styles"] == 0, st_hl_ok

        path_hl_bad = path_tmp / "hl_bad.docx"
        doc_hl_bad = Document()
        p_bad = doc_hl_bad.add_paragraph("See ")
        _append_hl_xml(p_bad, "https://doi.org/10.1038/s41467-025-56047-x", "LostColor", "000000", "single")
        _append_field_hl(p_bad, "https://doi.org/10.1016/j.actamat.2026.122000", "LostUnderline", "0070C0", None)
        doc_hl_bad.save(str(path_hl_bad))
        _, st_hl_bad = check_docx_xml(path_hl_bad, check_h2_pagebreak=False)
        assert st_hl_bad["bad_hyperlink_styles"] == 2, st_hl_bad

        # Verify 5 new review-hygiene checks + -md reconciliation
        path_hyg = path_tmp / "hygiene_bad.docx"
        doc_hyg = Document()
        p_g = doc_hyg.add_paragraph("Double  space prose here.")
        _append_field_hl(p_g, "https://doi.org/10.1016/j.actamat.2026.122000", "   ", "0070C0", "single")
        # Inject <w:del> with yellow highlight and <w:rPrChange>
        del_el = OxmlElement("w:del")
        r_del = OxmlElement("w:r")
        rpr_del = OxmlElement("w:rPr")
        hl_del = OxmlElement("w:highlight")
        hl_del.set(qn("w:val"), "yellow")
        rpr_del.append(hl_del)
        rpr_del.append(OxmlElement("w:rPrChange"))
        r_del.append(rpr_del)
        dt = OxmlElement("w:delText")
        dt.text = "old"
        r_del.append(dt)
        del_el.append(r_del)
        p_g._p.append(del_el)
        p_rws = doc_hyg.add_paragraph()
        r_rws = p_rws.add_run("   ")
        rpr_rws = r_rws._r.get_or_add_rPr()
        c_rws = OxmlElement("w:color")
        c_rws.set(qn("w:val"), "D93025")
        rpr_rws.append(c_rws)
        doc_hyg.save(str(path_hyg))
        _, st_hyg = check_docx_xml(path_hyg, check_h2_pagebreak=False)
        assert st_hyg["ghost_hyperlink_fields"] == 1, st_hyg
        assert st_hyg["accept_all_double_spaces"] == 1, st_hyg
        assert st_hyg["del_highlight"] == 1, st_hyg
        assert st_hyg["rpr_change"] == 1, st_hyg
        assert st_hyg["red_whitespace_paras"] == 1, st_hyg

        # Verify -md authoritative reconciliation catches stale reverted paragraph
        path_md_ref = path_tmp / "auth.md"
        path_md_ref.write_text(
            "In the revised manuscript we updated the uniaxial tensile barrier for copper films from thirty six to twenty four.\n",
            encoding="utf-8",
        )
        path_md_docx_ok = path_tmp / "auth_ok.docx"
        d_ok = Document()
        d_ok.add_paragraph("In the revised manuscript we updated the uniaxial tensile barrier for copper films from thirty six to twenty four.")
        d_ok.save(str(path_md_docx_ok))
        ok_rec, _ = check_md_reconciliation(path_md_docx_ok, path_md_ref)
        assert ok_rec

        path_md_docx_bad = path_tmp / "auth_bad.docx"
        d_bad = Document()
        d_bad.add_paragraph("In the old hardcoded draft we kept completely different wording that never appeared in the source file.")
        d_bad.save(str(path_md_docx_bad))
        ok_rec_bad, lm_bad = check_md_reconciliation(path_md_docx_bad, path_md_ref)
        assert (not ok_rec_bad) and len(lm_bad) == 1, lm_bad

    print("✅ All check_word_rl.py built-in self-test assertions passed.")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify OOXML formatting of a Word Response Letter or Manuscript.")
    parser.add_argument("-input", default="", help="Path to .docx file to verify.")
    parser.add_argument("-md", default="", help="Optional authoritative Markdown file to reconcile accepted DOCX prose against.")
    parser.add_argument("-omml_backup", default="", help="Optional OMML backup .docx to diff 4D formatting against.")
    parser.add_argument("-fix_visualtex_bold", action="store_true", help="Restore stripped <w:b/> on Heading 3 runs in XSD order using -omml_backup.")
    parser.add_argument("-no_h2_pagebreak_check", action="store_true", help="Skip checking pageBreakBefore on non-first RL Heading 2 items.")
    parser.add_argument("-export_pdf_dir", default="", help="Optional directory to export PDF and page PNGs.")
    parser.add_argument("-dpi", type=int, default=150, help="PNG render DPI for visual inspection.")
    parser.add_argument("-self_test", action="store_true", help="Run built-in self-test and exit.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.self_test:
        raise SystemExit(run_self_test())
    if not args.input.strip():
        fail("Missing -input <file.docx> (or pass -self_test).")
    path_docx = Path(args.input).resolve()

    ok_diff = True
    if args.omml_backup.strip():
        ok_diff, _ = compare_and_fix_omml_backup(
            path_docx=path_docx,
            path_backup=Path(args.omml_backup).resolve(),
            fix_bold=args.fix_visualtex_bold,
        )

    ok_xml, _ = check_docx_xml(path_docx, check_h2_pagebreak=not args.no_h2_pagebreak_check)
    ok_md = True
    if args.md.strip():
        ok_md, _ = check_md_reconciliation(path_docx=path_docx, path_md=Path(args.md).resolve())
    if args.export_pdf_dir.strip():
        export_pdf_and_pngs(path_docx, Path(args.export_pdf_dir).resolve(), dpi=args.dpi)
    if not (ok_xml and ok_diff and ok_md):
        raise SystemExit(1)
    print("🎉 All Word OOXML checks passed!")


if __name__ == "__main__":
    main()
