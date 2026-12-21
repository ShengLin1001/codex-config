#!/usr/bin/env python3
"""Surgically inject declarative edits as native Word Track Changes into existing .docx files.

Preserves 100% of existing revisions, comments, styles, and MathType 7 OLEs (Equation.DSMT4)
without regenerating OLE binaries or triggering Word's destructive Compare Documents diff.

Functions:
    collect_active_stream: Extract active paragraph text (atomic barriers -> U+E000) and run spans.
    accept_revisions_by_authors: Selectively accept tracked revisions by author while preserving all comments.
    strip_run_color: Strip review-only highlight text color (e.g. #7030A0) while protecting hyperlinks.
    apply_tracked_replace: Apply word-level tracked <w:del>/<w:ins> replacement inside a paragraph.
    insert_tracked_hyperlinks: Insert clickable <w:hyperlink><w:ins> nodes after an anchor marker.
    delete_tracked_field: Mark a complex Word HYPERLINK field (and optional prefix) as deleted.
    underline_active_range: Apply tracked single underline across a span (tolerates embedded OLEs).
    delete_paragraph_tracked: Mark all active runs, fields, hyperlinks, and paragraph mark deleted.
    clear_paragraph_highlight: Remove highlight runs (optionally restricted to one highlight color).
    replace_image_in_docx: Resample and swap an inline figure in word/media/ with proportional EMU.
    fix_all_doi_styles: Enforce #0070C0 blue + single underline on all http(s) hyperlinks/fields.
    fix_lnnum_schema: Remove schema-invalid w:countBy="0" / w:start="0" on <w:lnNumType>.
    resolve_output_path_with_lock_check: Detect Word lock files and optionally pick a non-conflicting path.
    apply_edits_to_docx: Orchestrate declarative JSON edits and integrity verification on a .docx.
    dump_paragraphs: Inspect 1-based paragraph indices, styles, OLE/image counts, and active text.
    run_self_test: Run end-to-end synthetic verification (including check_word_rl and officecli).
"""

from __future__ import annotations

import argparse
import copy
import difflib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from lxml import etree
from PIL import Image

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XML_NS = "http://www.w3.org/XML/1998/namespace"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"

W = f"{{{W_NS}}}"
M = f"{{{M_NS}}}"
R = f"{{{R_NS}}}"
XML = f"{{{XML_NS}}}"
WP = f"{{{WP_NS}}}"
A = f"{{{A_NS}}}"
REL = f"{{{REL_NS}}}"
CT = f"{{{CT_NS}}}"

DEFAULT_AUTHOR = "Jun Pei"
DEFAULT_INSERT_COLOR = "7030A0"  # Deep purple for self-review rounds; use -mode for_advisor (inherit) for advisor copy
DOI_BLUE = "0070C0"
ATOMIC_BARRIER = "\uE000"

DICT_MODE_PRESETS: dict[str, dict[str, Any]] = {
    "self_review": {
        "insert_color": DEFAULT_INSERT_COLOR,
        "fix_doi_styles": True,
        "fix_lnnum_schema": True,
        "enable_track_revisions": True,
    },
    "for_advisor": {
        "insert_color": None,
        "fix_doi_styles": True,
        "fix_lnnum_schema": True,
        "enable_track_revisions": True,
    },
    "make_baseline": {
        "insert_color": None,
        "fix_doi_styles": False,
        "fix_lnnum_schema": True,
        "enable_track_revisions": False,
    },
}

LSTRIP_COLOR_TARGETS = ("remove", "black", "yellow_highlight")

# Strict OOXML CT_RPr element ordering (ECMA-376) to satisfy officecli validate / Word XSD
LRPR_ORDER = [
    "rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps",
    "strike", "dstrike", "outline", "shadow", "emboss", "imprint",
    "noProof", "snapToGrid", "vanish", "webHidden", "color", "spacing",
    "w", "kern", "position", "sz", "szCs", "highlight", "u", "effect",
    "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang",
    "eastAsianLayout", "specVanish", "oMath", "rPrChange",
]
DICT_RPR_RANK = {tag: idx for idx, tag in enumerate(LRPR_ORDER)}

# Strict OOXML CT_PPr trailing-element ordering so <w:rPr> never lands after sectPr/pPrChange
LPPR_TAIL_TAGS = {"sectPr", "pPrChange"}

# Strict OOXML CT_ParaRPr leading change tags before standard CT_RPr children
LPARA_RPR_LEAD_ORDER = ["ins", "del", "moveFrom", "moveTo"]

LATOMIC_RUN_CHILDREN = {
    "object", "drawing", "pict", "fldChar", "instrText",
    "footnoteReference", "endnoteReference", "tab", "br", "cr",
    "sym", "noBreakHyphen", "softHyphen", "pgNum",
}

LREVISION_TAGS = {
    "ins", "del", "rPrChange", "pPrChange", "sectPrChange",
    "tblPrChange", "trPrChange", "tcPrChange", "tblGridChange",
    "moveFrom", "moveTo", "moveFromRangeStart", "moveFromRangeEnd",
    "moveToRangeStart", "moveToRangeEnd",
}

DICT_CODEC_META = {
    "jpeg": {"ext": "jpg", "pil_format": "JPEG", "content_type": "image/jpeg"},
    "jpg": {"ext": "jpg", "pil_format": "JPEG", "content_type": "image/jpeg"},
    "png": {"ext": "png", "pil_format": "PNG", "content_type": "image/png"},
}

# Strict OOXML CT_Settings prefix tags that precede <w:trackRevisions/> in ECMA-376
LSETTINGS_BEFORE_TRACK_REV = {
    "writeProtection", "view", "zoom", "removePersonalInformation",
    "removeDateAndTime", "doNotDisplayPageBoundaries", "displayBackgroundShape",
    "printPostScriptOverText", "printFractionalCharacterWidth", "printFormsData",
    "embedTrueTypeFonts", "embedSystemFonts", "saveSubsetFonts", "saveFormsData",
    "mirrorMargins", "alignBordersAndEdges", "bordersDoNotSurroundHeader",
    "bordersDoNotSurroundFooter", "gutterAtTop", "hideSpellingErrors",
    "hideGrammaticalErrors", "activeWritingStyle", "proofState", "formsDesign",
    "attachedTemplate", "linkStyles", "stylePaneFormatFilter",
    "stylePaneSortMethod", "documentType", "mailMerge", "revisionView",
}

RE_HYPERLINK_INSTR = re.compile(r"\bHYPERLINK\b.*https?://", re.IGNORECASE)
RE_HEX_COLOR = re.compile(r"^[0-9A-Fa-f]{6}$")


def fail(msg: str) -> None:
    """Print an error message and exit with status 1."""
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def warn(msg: str) -> None:
    """Print a warning message without exiting."""
    print(f"⚠️  {msg}")


def check_positive_int(val: Any, name: str) -> int:
    """Validate that val is a positive integer and return it as int."""
    try:
        ival = int(val)
    except (TypeError, ValueError):
        fail(f"{name} must be a positive integer, got {val!r}")
    if ival <= 0:
        fail(f"{name} must be > 0, got {ival}")
    return ival


def normalize_color_arg(raw_color: str | None) -> str | None:
    """Normalize color option: 'inherit'/'none'/'' -> None, '#RRGGBB'/'RRGGBB' -> 'RRGGBB'."""
    if raw_color is None:
        return None
    s = str(raw_color).strip()
    if not s or s.lower() in ("inherit", "none", "auto"):
        return None
    if s.startswith("#"):
        s = s[1:]
    if not RE_HEX_COLOR.match(s):
        fail(f"Invalid 6-digit hex color: {raw_color!r} (expected e.g. '7030A0' or 'inherit')")
    return s.upper()


def get_utc_now_iso() -> str:
    """Return current UTC timestamp formatted for OOXML w:date attributes."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class IdAlloc:
    """Monotonic allocator for globally unique OOXML revision w:id attributes."""

    def __init__(self, root: etree._Element) -> None:
        max_id = 0
        for el in root.iter():
            v = el.attrib.get(f"{W}id")
            if v and v.isdigit():
                max_id = max(max_id, int(v))
        self._next = max_id + 100

    def next_id(self) -> str:
        val = str(self._next)
        self._next += 1
        return val


def set_rpr_child(
    rpr: etree._Element,
    local_tag: str,
    dict_attribs: dict[str, str] | None = None,
) -> etree._Element:
    """Insert or replace a child inside <w:rPr> in strict OOXML CT_RPr XSD order."""
    full_tag = f"{W}{local_tag}"
    existing = rpr.find(full_tag)
    if existing is not None:
        rpr.remove(existing)
    elem = etree.Element(full_tag)
    if dict_attribs:
        for k, v in dict_attribs.items():
            elem.set(k, v)
    target_rank = DICT_RPR_RANK.get(local_tag, 999)
    insert_idx = len(rpr)
    for idx, child in enumerate(rpr):
        c_local = etree.QName(child).localname
        if DICT_RPR_RANK.get(c_local, 999) > target_rank:
            insert_idx = idx
            break
    rpr.insert(insert_idx, elem)
    return elem


def remove_rpr_child(rpr: etree._Element | None, local_tag: str) -> None:
    """Remove a named direct child from <w:rPr> if present."""
    if rpr is None:
        return
    el = rpr.find(f"{W}{local_tag}")
    if el is not None:
        rpr.remove(el)


def ensure_rpr(r_elem: etree._Element) -> etree._Element:
    """Return existing <w:rPr> on a run or create one at index 0."""
    rpr = r_elem.find(f"{W}rPr")
    if rpr is None:
        rpr = etree.Element(f"{W}rPr")
        r_elem.insert(0, rpr)
    return rpr


def clone_rpr_clean(r_elem: etree._Element | None) -> etree._Element:
    """Clone <w:rPr> from a template run while stripping any prior <w:rPrChange>."""
    if r_elem is not None and r_elem.find(f"{W}rPr") is not None:
        rpr = copy.deepcopy(r_elem.find(f"{W}rPr"))
        remove_rpr_child(rpr, "rPrChange")
        return rpr
    rpr = etree.Element(f"{W}rPr")
    set_rpr_child(
        rpr,
        "rFonts",
        {
            f"{W}ascii": "Times New Roman",
            f"{W}hAnsi": "Times New Roman",
            f"{W}cs": "Times New Roman",
            f"{W}eastAsia": "宋体",
        },
    )
    set_rpr_child(rpr, "sz", {f"{W}val": "24"})
    set_rpr_child(rpr, "szCs", {f"{W}val": "24"})
    return rpr


def make_text_run(
    text: str,
    template_run: etree._Element | None,
    color_hex: str | None = DEFAULT_INSERT_COLOR,
    italic: bool | None = None,
    underline: str | None = None,
    preserve_highlight: bool = True,
) -> etree._Element:
    """Build a schema-valid <w:r> inheriting typography from template_run."""
    r = etree.Element(f"{W}r")
    rpr = clone_rpr_clean(template_run)
    if not preserve_highlight:
        remove_rpr_child(rpr, "highlight")
    if color_hex is not None:
        set_rpr_child(rpr, "color", {f"{W}val": color_hex})
    if italic is True:
        set_rpr_child(rpr, "i")
    elif italic is False:
        remove_rpr_child(rpr, "i")
    if underline is not None:
        set_rpr_child(rpr, "u", {f"{W}val": underline})
    r.append(rpr)
    t = etree.SubElement(r, f"{W}t")
    t.set(f"{XML}space", "preserve")
    t.text = text
    return r


def is_atomic_run(r_elem: etree._Element) -> bool:
    """Return True if <w:r> holds an OLE object, drawing, field control, or break."""
    for ch in r_elem:
        loc = etree.QName(ch).localname
        if loc in LATOMIC_RUN_CHILDREN:
            return True
    return False


def get_run_text(r_elem: etree._Element) -> str:
    """Concatenate all <w:t> text nodes directly under <w:r>."""
    return "".join((t.text or "") for t in r_elem.findall(f"{W}t"))


def flatten_single_t_runs(p_elem: etree._Element) -> None:
    """Normalize every active non-atomic <w:r> to hold at most one <w:t> child."""
    for r in list(p_elem.iter(f"{W}r")):
        anc = r.getparent()
        skip = False
        while anc is not None and anc is not p_elem:
            if etree.QName(anc).localname in ("del", "moveFrom", "rPrChange", "pPr"):
                skip = True
                break
            anc = anc.getparent()
        if skip or is_atomic_run(r):
            continue
        lt = r.findall(f"{W}t")
        if len(lt) > 1:
            combined = "".join(t.text or "" for t in lt)
            lt[0].text = combined
            lt[0].set(f"{XML}space", "preserve")
            for extra in lt[1:]:
                r.remove(extra)


def split_run_at(r_elem: etree._Element, offset: int) -> tuple[etree._Element, etree._Element]:
    """Split a single-<w:t> active run at character offset (0 < offset < len)."""
    t = r_elem.find(f"{W}t")
    if t is None or t.text is None:
        fail("Cannot split a run without text.")
    txt = t.text
    if not (0 < offset < len(txt)):
        fail(f"Split offset {offset} out of bounds for text length {len(txt)}.")
    r_right = copy.deepcopy(r_elem)
    t.text = txt[:offset]
    t.set(f"{XML}space", "preserve")
    t_r = r_right.find(f"{W}t")
    if t_r is None:
        fail("Cloned run missing <w:t> child.")
    t_r.text = txt[offset:]
    t_r.set(f"{XML}space", "preserve")
    parent = r_elem.getparent()
    if parent is None:
        fail("Run to split has no parent element.")
    idx = list(parent).index(r_elem)
    parent.insert(idx + 1, r_right)
    return r_elem, r_right


def collect_active_stream(
    p_elem: etree._Element,
) -> tuple[str, list[tuple[int, int, etree._Element]]]:
    """Extract active text stream (atomic elements -> U+E000) and run span index.

    Transparently skips comment anchors (<w:commentRangeStart/End>, <w:commentReference>)
    and bookmarks so comments remain intact without disrupting text matching.

    Args:
        p_elem: Target <w:p> lxml element.

    Returns:
        Tuple of (active_stream_str, list of (start_offset, end_offset, w:r element)).
    """
    flatten_single_t_runs(p_elem)
    lchar: list[str] = []
    lspan: list[tuple[int, int, etree._Element]] = []
    pos = 0
    in_field_instr = False

    def walk(node: etree._Element) -> None:
        nonlocal pos, in_field_instr
        for ch in list(node):
            loc = etree.QName(ch).localname
            if loc in (
                "pPr", "del", "moveFrom", "bookmarkStart", "bookmarkEnd",
                "proofErr", "commentRangeStart", "commentRangeEnd",
                "permStart", "permEnd",
            ):
                continue
            if loc in ("oMath", "oMathPara"):
                lchar.append(ATOMIC_BARRIER)
                pos += 1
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
                    lchar.append(ATOMIC_BARRIER)
                    pos += 1
                    continue
                if in_field_instr or ch.find(f"{W}instrText") is not None:
                    lchar.append(ATOMIC_BARRIER)
                    pos += 1
                    continue
                if ch.find(f"{W}commentReference") is not None and not get_run_text(ch):
                    continue
                if is_atomic_run(ch):
                    lchar.append(ATOMIC_BARRIER)
                    pos += 1
                    continue
                txt = get_run_text(ch)
                if txt:
                    lspan.append((pos, pos + len(txt), ch))
                    lchar.append(txt)
                    pos += len(txt)

    walk(p_elem)
    return "".join(lchar), lspan


def find_match_offset(
    stream: str,
    needle: str,
    occurrence: int | None = None,
    label: str = "substring",
) -> int:
    """Locate needle in stream, enforcing uniqueness unless 1-based occurrence is specified."""
    if not needle:
        fail(f"Empty {label} is not allowed.")
    lpos: list[int] = []
    start = 0
    while True:
        idx = stream.find(needle, start)
        if idx < 0:
            break
        lpos.append(idx)
        start = idx + 1
    if occurrence is None:
        if len(lpos) != 1:
            preview = stream.replace(ATOMIC_BARRIER, "<OBJ>")[:200]
            fail(f"Expected 1 match for {label} {needle[:90]!r}, found {len(lpos)}. Stream preview: {preview!r}")
        return lpos[0]
    occ = check_positive_int(occurrence, "occurrence")
    if occ > len(lpos):
        fail(f"Requested occurrence={occ} for {label} {needle[:90]!r}, but only found {len(lpos)} match(es).")
    return lpos[occ - 1]


def insert_ins_node_safely(
    anchor_parent: etree._Element,
    anchor_idx: int,
    ins_elem: etree._Element,
    id_alloc: IdAlloc,
) -> None:
    """Insert <w:ins> cleanly; split any enclosing <w:ins> so <w:ins> is never nested."""
    if etree.QName(anchor_parent).localname != "ins":
        anchor_parent.insert(anchor_idx, ins_elem)
        return
    outer_parent = anchor_parent.getparent()
    if outer_parent is None:
        fail("Outer <w:ins> has no parent element.")
    outer_idx = list(outer_parent).index(anchor_parent)
    lchild = list(anchor_parent)
    if anchor_idx <= 0:
        insert_ins_node_safely(outer_parent, outer_idx, ins_elem, id_alloc)
    elif anchor_idx >= len(lchild):
        insert_ins_node_safely(outer_parent, outer_idx + 1, ins_elem, id_alloc)
    else:
        dict_right_attr = dict(anchor_parent.attrib)
        dict_right_attr[f"{W}id"] = id_alloc.next_id()
        right_outer = etree.Element(anchor_parent.tag, dict_right_attr)
        for ch in lchild[anchor_idx:]:
            anchor_parent.remove(ch)
            right_outer.append(ch)
        outer_parent.insert(outer_idx + 1, right_outer)
        insert_ins_node_safely(outer_parent, outer_idx + 1, ins_elem, id_alloc)


def wrap_run_as_del(
    r_elem: etree._Element,
    id_alloc: IdAlloc,
    author: str,
    date_iso: str,
) -> etree._Element:
    """Convert an active text <w:r> in place into <w:del><w:r><w:delText>...</w:delText></w:r></w:del>."""
    parent = r_elem.getparent()
    if parent is None:
        fail("Run to delete has no parent element.")
    idx = list(parent).index(r_elem)
    del_el = etree.Element(
        f"{W}del",
        {f"{W}id": id_alloc.next_id(), f"{W}author": author, f"{W}date": date_iso},
    )
    for t in r_elem.findall(f"{W}t"):
        t.tag = f"{W}delText"
        t.set(f"{XML}space", "preserve")
    parent.remove(r_elem)
    del_el.append(r_elem)
    parent.insert(idx, del_el)
    return del_el


def wrap_field_run_as_del(
    r_elem: etree._Element,
    id_alloc: IdAlloc,
    author: str,
    date_iso: str,
) -> etree._Element:
    """Wrap a field structural run (<w:fldChar>/<w:instrText>) in <w:del>."""
    parent = r_elem.getparent()
    if parent is None:
        fail("Field run to delete has no parent element.")
    idx = list(parent).index(r_elem)
    del_el = etree.Element(
        f"{W}del",
        {f"{W}id": id_alloc.next_id(), f"{W}author": author, f"{W}date": date_iso},
    )
    for it in r_elem.findall(f"{W}instrText"):
        it.tag = f"{W}delInstrText"
        it.set(f"{XML}space", "preserve")
    for t in r_elem.findall(f"{W}t"):
        t.tag = f"{W}delText"
        t.set(f"{XML}space", "preserve")
    parent.remove(r_elem)
    del_el.append(r_elem)
    parent.insert(idx, del_el)
    return del_el


def tokenize_words(s: str) -> list[str]:
    """Split text into alternating non-whitespace tokens and whitespace runs."""
    return re.findall(r"\S+|\s+", s)


def apply_tracked_replace(
    p_elem: etree._Element,
    old_sub: str,
    new_sub: str,
    id_alloc: IdAlloc,
    author: str = DEFAULT_AUTHOR,
    date_iso: str = "",
    color_hex: str | None = DEFAULT_INSERT_COLOR,
    keep_highlight: bool = True,
    occurrence: int | None = None,
) -> int:
    """Apply word-level tracked <w:del>/<w:ins> replacement for old_sub -> new_sub in p_elem.

    Args:
        p_elem: Target <w:p> element.
        old_sub: Exact substring in the paragraph's active text stream.
        new_sub: Replacement string (empty string performs pure deletion).
        id_alloc: Globally unique revision ID allocator.
        author: Revision author name (w:author).
        date_iso: Revision ISO-8601 UTC timestamp (w:date).
        color_hex: 6-digit hex color for newly inserted runs, or None to inherit template color.
        keep_highlight: Whether newly inserted runs inherit template <w:highlight>.
        occurrence: Optional 1-based match index when old_sub appears more than once.

    Returns:
        Number of word-level diff operations applied.
    """
    if old_sub == new_sub:
        warn(f"Skipping no-op replace where old == new ({old_sub[:60]!r})")
        return 0
    date_use = date_iso or get_utc_now_iso()
    stream, _ = collect_active_stream(p_elem)
    base_start = find_match_offset(stream, old_sub, occurrence=occurrence, label="replace.old")

    ltok_old = tokenize_words(old_sub)
    ltok_new = tokenize_words(new_sub)
    sm = difflib.SequenceMatcher(None, ltok_old, ltok_new)
    lop: list[tuple[str, int, int, str]] = []
    char_off = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        old_seg = "".join(ltok_old[i1:i2])
        new_seg = "".join(ltok_new[j1:j2])
        if tag != "equal":
            lop.append((tag, base_start + char_off, base_start + char_off + len(old_seg), new_seg))
        char_off += len(old_seg)

    # Apply right-to-left so earlier character offsets remain invariant across splits
    for _tag, seg_start, seg_end, new_seg in reversed(lop):
        _, lspan_now = collect_active_stream(p_elem)
        if seg_end > seg_start:
            for s, e, r in list(lspan_now):
                if s < seg_end < e:
                    split_run_at(r, seg_end - s)
                    break
            _, lspan_now = collect_active_stream(p_elem)
            for s, e, r in list(lspan_now):
                if s < seg_start < e:
                    split_run_at(r, seg_start - s)
                    break
            _, lspan_now = collect_active_stream(p_elem)
            ltarget_run = [r for s, e, r in lspan_now if s >= seg_start and e <= seg_end]
            if not ltarget_run:
                fail(f"No active runs matched range [{seg_start}:{seg_end}] for {old_sub[:60]!r}.")
            template_r = ltarget_run[0]
            last_del = None
            for r in ltarget_run:
                last_del = wrap_run_as_del(r, id_alloc, author, date_use)
            if new_seg:
                ins_el = etree.Element(
                    f"{W}ins",
                    {f"{W}id": id_alloc.next_id(), f"{W}author": author, f"{W}date": date_use},
                )
                ins_el.append(
                    make_text_run(
                        new_seg,
                        template_r,
                        color_hex=color_hex,
                        preserve_highlight=keep_highlight,
                    )
                )
                if last_del is None or last_del.getparent() is None:
                    fail("Internal error: missing parent after wrapping deleted run.")
                anc = last_del.getparent()
                ins_idx = list(anc).index(last_del) + 1
                insert_ins_node_safely(anc, ins_idx, ins_el, id_alloc)
        else:
            anchor_r = None
            insert_after = True
            for s, e, r in lspan_now:
                if s < seg_start < e:
                    left_r, _ = split_run_at(r, seg_start - s)
                    anchor_r = left_r
                    insert_after = True
                    break
                if e == seg_start:
                    anchor_r = r
                    insert_after = True
                    break
                if s == seg_start:
                    anchor_r = r
                    insert_after = False
                    break
            if anchor_r is None or anchor_r.getparent() is None:
                fail(f"Could not locate insertion anchor at offset {seg_start}.")
            ins_el = etree.Element(
                f"{W}ins",
                {f"{W}id": id_alloc.next_id(), f"{W}author": author, f"{W}date": date_use},
            )
            ins_el.append(
                make_text_run(
                    new_seg,
                    anchor_r,
                    color_hex=color_hex,
                    preserve_highlight=keep_highlight,
                )
            )
            anc = anchor_r.getparent()
            idx = list(anc).index(anchor_r) + (1 if insert_after else 0)
            insert_ins_node_safely(anc, idx, ins_el, id_alloc)

    return len(lop)


def fix_duplicate_revision_ids(root: etree._Element, id_alloc: IdAlloc) -> int:
    """Ensure every tracked-change element in document.xml has a globally unique w:id."""
    seen: set[str] = set()
    fixed = 0
    for el in root.iter():
        loc = etree.QName(el).localname
        if loc in LREVISION_TAGS:
            wid = el.attrib.get(f"{W}id")
            if not wid or wid in seen:
                wid = id_alloc.next_id()
                el.set(f"{W}id", wid)
                fixed += 1
            seen.add(wid)
    return fixed


def underline_active_range(
    p_elem: etree._Element,
    start_marker: str,
    end_marker: str,
    id_alloc: IdAlloc,
    author: str = DEFAULT_AUTHOR,
    date_iso: str = "",
    occurrence: int | None = None,
) -> int:
    """Apply tracked single underline (<w:u w:val='single'/> + <w:rPrChange>) from start through end.

    Args:
        p_elem: Target <w:p> element.
        start_marker: Starting text anchor in active stream.
        end_marker: Ending text anchor occurring at or after start_marker.
        id_alloc: Globally unique revision ID allocator.
        author: Revision author name.
        date_iso: Revision UTC ISO timestamp.
        occurrence: Optional 1-based occurrence of start_marker.

    Returns:
        Count of runs updated with single underline.
    """
    date_use = date_iso or get_utc_now_iso()
    stream, lspan = collect_active_stream(p_elem)
    s_pos = find_match_offset(stream, start_marker, occurrence=occurrence, label="underline.start")
    e_idx = stream.find(end_marker, s_pos)
    if e_idx < 0:
        fail(f"underline.end {end_marker!r} not found after underline.start {start_marker!r}.")
    e_pos = e_idx + len(end_marker)

    for s, e, r in list(lspan):
        if s < e_pos < e:
            split_run_at(r, e_pos - s)
            break
    _, lspan = collect_active_stream(p_elem)
    for s, e, r in list(lspan):
        if s < s_pos < e:
            split_run_at(r, s_pos - s)
            break
    _, lspan = collect_active_stream(p_elem)

    updated = 0
    for s, e, r in lspan:
        if s >= s_pos and e <= e_pos:
            rpr = ensure_rpr(r)
            cur_u = rpr.find(f"{W}u")
            if cur_u is not None and cur_u.attrib.get(f"{W}val") == "single":
                continue
            anc = r.getparent()
            is_same_author_ins = (
                anc is not None
                and etree.QName(anc).localname == "ins"
                and anc.attrib.get(f"{W}author") == author
            )
            if not is_same_author_ins and rpr.find(f"{W}rPrChange") is None:
                old_rpr = copy.deepcopy(rpr)
                remove_rpr_child(old_rpr, "rPrChange")
                rchg = etree.Element(
                    f"{W}rPrChange",
                    {f"{W}id": id_alloc.next_id(), f"{W}author": author, f"{W}date": date_use},
                )
                rchg.append(old_rpr)
                set_rpr_child(rpr, "u", {f"{W}val": "single"})
                set_rpr_child(rpr, "rPrChange", dict(rchg.attrib))
                # Attach old_rpr inside the XSD-ordered rPrChange element
                rchg_inserted = rpr.find(f"{W}rPrChange")
                if rchg_inserted is not None:
                    rchg_inserted.append(old_rpr)
            else:
                set_rpr_child(rpr, "u", {f"{W}val": "single"})
            updated += 1
    return updated


def parse_italic_label(label: str) -> list[tuple[str, bool]]:
    """Parse lightweight '*italic*' markup in hyperlink labels into (text, is_italic) pairs."""
    lpart: list[tuple[str, bool]] = []
    pos = 0
    for m in re.finditer(r"\*([^*]+)\*", label):
        if m.start() > pos:
            lpart.append((label[pos:m.start()], False))
        lpart.append((m.group(1), True))
        pos = m.end()
    if pos < len(label):
        lpart.append((label[pos:], False))
    return lpart or [(label, False)]


def add_external_hyperlink_rel(rels_root: etree._Element, url: str) -> str:
    """Append an External hyperlink relationship to word/_rels/document.xml.rels."""
    max_n = 0
    for el in rels_root:
        rid = el.attrib.get("Id", "")
        m = re.match(r"rId(\d+)$", rid)
        if m:
            max_n = max(max_n, int(m.group(1)))
    new_rid = f"rId{max_n + 1}"
    etree.SubElement(
        rels_root,
        f"{REL}Relationship",
        {
            "Id": new_rid,
            "Type": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
            "Target": url,
            "TargetMode": "External",
        },
    )
    return new_rid


def build_tracked_hyperlink(
    rels_root: etree._Element,
    id_alloc: IdAlloc,
    url: str,
    lpart: list[tuple[str, bool]],
    template_run: etree._Element | None,
    author: str,
    date_iso: str,
) -> etree._Element:
    """Create <w:hyperlink r:id='...'><w:ins>...</w:ins></w:hyperlink> with #0070C0 + single underline."""
    rid = add_external_hyperlink_rel(rels_root, url)
    hl = etree.Element(f"{W}hyperlink", {f"{R}id": rid, f"{W}history": "1"})
    ins = etree.SubElement(
        hl,
        f"{W}ins",
        {f"{W}id": id_alloc.next_id(), f"{W}author": author, f"{W}date": date_iso},
    )
    for txt, is_italic in lpart:
        ins.append(
            make_text_run(
                txt,
                template_run,
                color_hex=DOI_BLUE,
                italic=is_italic,
                underline="single",
                preserve_highlight=False,
            )
        )
    return hl


def insert_inline_nodes_after_marker(
    p_elem: etree._Element,
    marker_text: str,
    lnode: list[etree._Element],
    id_alloc: IdAlloc,
    occurrence: int | None = None,
) -> None:
    """Split run right after marker_text and insert lnode as direct children of p_elem."""
    stream, lspan = collect_active_stream(p_elem)
    end_pos = find_match_offset(stream, marker_text, occurrence=occurrence, label="after") + len(marker_text)
    for s, e, r in list(lspan):
        if s < end_pos < e:
            split_run_at(r, end_pos - s)
            break
    _, lspan = collect_active_stream(p_elem)
    anchor_r = None
    for s, e, r in lspan:
        if e == end_pos:
            anchor_r = r
            break
    if anchor_r is None or anchor_r.getparent() is None:
        fail(f"Could not resolve run immediately ending at marker {marker_text!r}.")

    anc = anchor_r.getparent()
    if anc is p_elem:
        idx = list(p_elem).index(anchor_r) + 1
        for k, node in enumerate(lnode):
            p_elem.insert(idx + k, node)
        return

    # Walk up if anchor_r sits inside <w:ins>; split outer <w:ins> so <w:hyperlink> sits directly in <w:p>
    if etree.QName(anc).localname != "ins" or anc.getparent() is not p_elem:
        fail(f"Unsupported container <{etree.QName(anc).localname}> for inline hyperlink insertion.")
    r_idx = list(anc).index(anchor_r)
    p_idx = list(p_elem).index(anc)
    lchild = list(anc)
    if r_idx + 1 < len(lchild):
        dict_right = dict(anc.attrib)
        dict_right[f"{W}id"] = id_alloc.next_id()
        right_ins = etree.Element(anc.tag, dict_right)
        for ch in lchild[r_idx + 1:]:
            anc.remove(ch)
            right_ins.append(ch)
        p_elem.insert(p_idx + 1, right_ins)
    for k, node in enumerate(lnode):
        p_elem.insert(p_idx + 1 + k, node)


def insert_tracked_hyperlinks(
    p_elem: etree._Element,
    rels_root: etree._Element,
    dict_op: dict[str, Any],
    id_alloc: IdAlloc,
    author: str,
    date_iso: str,
    default_color: str | None,
) -> int:
    """Insert one or more tracked clickable hyperlinks after an anchor marker in p_elem."""
    marker = dict_op.get("after", "")
    llink = dict_op.get("links", [])
    if not marker or not llink:
        fail("insert_hyperlinks entry requires non-empty 'after' and 'links'.")
    sep = dict_op.get("separator", ", ")
    suffix = dict_op.get("suffix", "")
    col_hex = normalize_color_arg(dict_op["color"]) if "color" in dict_op else default_color
    keep_hl = bool(dict_op.get("keep_highlight", False))
    occ = dict_op.get("occurrence")

    # Borrow typography from first active text run in paragraph
    _, lspan = collect_active_stream(p_elem)
    tmpl_r = lspan[0][2] if lspan else p_elem.find(f".//{W}r")

    lnode: list[etree._Element] = []
    for k, dict_link in enumerate(llink):
        url = str(dict_link.get("url", "")).strip()
        if not url:
            fail("insert_hyperlinks link entry missing 'url'.")
        if "parts" in dict_link:
            lpart = [(str(txt), bool(ital)) for txt, ital in dict_link["parts"]]
        else:
            label = str(dict_link.get("label", url))
            lpart = parse_italic_label(label)
        if k > 0 and sep:
            sep_ins = etree.Element(
                f"{W}ins",
                {f"{W}id": id_alloc.next_id(), f"{W}author": author, f"{W}date": date_iso},
            )
            sep_ins.append(make_text_run(sep, tmpl_r, color_hex=col_hex, preserve_highlight=keep_hl))
            lnode.append(sep_ins)
        lnode.append(build_tracked_hyperlink(rels_root, id_alloc, url, lpart, tmpl_r, author, date_iso))

    if suffix:
        suf_ins = etree.Element(
            f"{W}ins",
            {f"{W}id": id_alloc.next_id(), f"{W}author": author, f"{W}date": date_iso},
        )
        suf_ins.append(make_text_run(suffix, tmpl_r, color_hex=col_hex, preserve_highlight=keep_hl))
        lnode.append(suf_ins)

    insert_inline_nodes_after_marker(p_elem, marker, lnode, id_alloc, occurrence=occ)
    return len(llink)


def _is_inside_del(el: etree._Element, stop_at: etree._Element) -> bool:
    anc = el.getparent()
    while anc is not None and anc is not stop_at:
        if etree.QName(anc).localname in ("del", "moveFrom"):
            return True
        anc = anc.getparent()
    return False


def delete_tracked_field(
    p_elem: etree._Element,
    url_contains: str,
    id_alloc: IdAlloc,
    author: str,
    date_iso: str,
    prefix: str = "",
) -> int:
    """Mark an active Word HYPERLINK field matching url_contains (and optional prefix) as deleted."""
    if not url_contains:
        fail("delete_fields entry requires non-empty 'url_contains'.")
    flatten_single_t_runs(p_elem)

    # Walk active runs in document order to group each begin..end complex field
    lrun_active = [r for r in p_elem.iter(f"{W}r") if not _is_inside_del(r, p_elem)]
    lfield_groups: list[tuple[str, list[etree._Element], etree._Element | None]] = []
    in_field = False
    in_instr = False
    lcur_runs: list[etree._Element] = []
    linstr: list[str] = []
    prev_text_run: etree._Element | None = None
    field_prev_run: etree._Element | None = None

    for r in lrun_active:
        fc = r.find(f"{W}fldChar")
        if fc is not None:
            ft = fc.attrib.get(f"{W}fldCharType", "")
            if ft == "begin":
                in_field = True
                in_instr = True
                lcur_runs = [r]
                linstr = []
                field_prev_run = prev_text_run
                continue
            if in_field:
                lcur_runs.append(r)
                if ft == "separate":
                    in_instr = False
                elif ft == "end":
                    lfield_groups.append(("".join(linstr), list(lcur_runs), field_prev_run))
                    in_field = False
                    in_instr = False
                    lcur_runs = []
                    linstr = []
                    field_prev_run = None
                continue
        if in_field:
            lcur_runs.append(r)
            if in_instr:
                linstr.append("".join(it.text or "" for it in r.findall(f"{W}instrText")))
        else:
            if not is_atomic_run(r) and get_run_text(r):
                prev_text_run = r

    lmatch = [g for g in lfield_groups if url_contains in g[0]]
    if len(lmatch) != 1:
        fail(f"delete_fields({url_contains!r}) expected 1 active field match, found {len(lmatch)}.")

    _instr_txt, ltarget_runs, pre_r = lmatch[0]
    if prefix:
        if pre_r is None:
            fail(f"delete_fields prefix {prefix!r} requested, but no preceding text run found.")
        pre_txt = get_run_text(pre_r)
        if not pre_txt.endswith(prefix):
            fail(f"Preceding run {pre_txt!r} does not end with expected prefix {prefix!r}.")
        if len(pre_txt) > len(prefix):
            _, right_r = split_run_at(pre_r, len(pre_txt) - len(prefix))
            wrap_run_as_del(right_r, id_alloc, author, date_iso)
        else:
            wrap_run_as_del(pre_r, id_alloc, author, date_iso)

    for fr in ltarget_runs:
        if fr.find(f"{W}fldChar") is not None or fr.find(f"{W}instrText") is not None:
            wrap_field_run_as_del(fr, id_alloc, author, date_iso)
        elif fr.find(f"{W}t") is not None:
            wrap_run_as_del(fr, id_alloc, author, date_iso)
    return 1


def _insert_ppr_rpr_xsd_order(ppr: etree._Element) -> etree._Element:
    """Return existing <w:pPr><w:rPr> or insert it before sectPr/pPrChange."""
    prpr = ppr.find(f"{W}rPr")
    if prpr is not None:
        return prpr
    prpr = etree.Element(f"{W}rPr")
    insert_idx = len(ppr)
    for idx, ch in enumerate(ppr):
        if etree.QName(ch).localname in LPPR_TAIL_TAGS:
            insert_idx = idx
            break
    ppr.insert(insert_idx, prpr)
    return prpr


def _insert_para_rpr_del_xsd_order(
    prpr: etree._Element,
    id_alloc: IdAlloc,
    author: str,
    date_iso: str,
) -> None:
    """Insert <w:del> inside <w:pPr><w:rPr> in strict CT_ParaRPr XSD order (after ins, before rStyle/...)."""
    if prpr.find(f"{W}del") is not None:
        return
    del_el = etree.Element(
        f"{W}del",
        {f"{W}id": id_alloc.next_id(), f"{W}author": author, f"{W}date": date_iso},
    )
    insert_idx = 0
    for idx, ch in enumerate(prpr):
        loc = etree.QName(ch).localname
        if loc == "ins":
            insert_idx = idx + 1
        else:
            break
    prpr.insert(insert_idx, del_el)


def delete_paragraph_tracked(
    p_elem: etree._Element,
    id_alloc: IdAlloc,
    author: str,
    date_iso: str,
) -> int:
    """Mark every active run, hyperlink run, field run, and paragraph mark in p_elem as deleted."""
    deleted_runs = 0

    def walk_del(container: etree._Element) -> None:
        nonlocal deleted_runs
        for el in list(container):
            loc = etree.QName(el).localname
            if loc in (
                "pPr", "del", "moveFrom", "commentRangeStart", "commentRangeEnd",
                "bookmarkStart", "bookmarkEnd", "proofErr",
            ):
                continue
            if loc == "r":
                if el.find(f"{W}commentReference") is not None and not get_run_text(el):
                    continue
                if el.find(f"{W}fldChar") is not None or el.find(f"{W}instrText") is not None:
                    wrap_field_run_as_del(el, id_alloc, author, date_iso)
                    deleted_runs += 1
                elif el.find(f"{W}t") is not None:
                    wrap_run_as_del(el, id_alloc, author, date_iso)
                    deleted_runs += 1
            elif loc in ("ins", "hyperlink", "moveTo", "smartTag"):
                walk_del(el)

    walk_del(p_elem)

    # Mark paragraph break deleted so Accept All removes the empty paragraph line
    ppr = p_elem.find(f"{W}pPr")
    if ppr is None:
        ppr = etree.Element(f"{W}pPr")
        p_elem.insert(0, ppr)
    prpr = _insert_ppr_rpr_xsd_order(ppr)
    _insert_para_rpr_del_xsd_order(prpr, id_alloc, author, date_iso)
    return deleted_runs


def clear_paragraph_highlight(p_elem: etree._Element, only_color: str = "") -> int:
    """Strip <w:highlight> (and matching rPrChange if cleared) from runs inside p_elem."""
    target = only_color.strip().lower()
    cleared = 0
    for r in p_elem.iter(f"{W}r"):
        rpr = r.find(f"{W}rPr")
        if rpr is None:
            continue
        hl = rpr.find(f"{W}highlight")
        if hl is None:
            continue
        val = hl.attrib.get(f"{W}val", "").strip().lower()
        if target and val != target:
            continue
        remove_rpr_child(rpr, "highlight")
        # Also remove highlight inside rPrChange if it was only recording highlight
        rchg = rpr.find(f"{W}rPrChange")
        if rchg is not None:
            old_rpr = rchg.find(f"{W}rPr")
            if old_rpr is not None:
                remove_rpr_child(old_rpr, "highlight")
        cleared += 1
    return cleared


def _ensure_content_type_ext(dict_files: dict[str, bytes], ext: str, content_type: str) -> None:
    """Ensure [Content_Types].xml declares a <Default Extension=...> for ext."""
    if "[Content_Types].xml" not in dict_files:
        return
    ct_root = etree.fromstring(dict_files["[Content_Types].xml"])
    ext_low = ext.lower()
    for el in ct_root.findall(f"{CT}Default"):
        if el.attrib.get("Extension", "").lower() == ext_low:
            return
    etree.SubElement(
        ct_root,
        f"{CT}Default",
        {"Extension": ext_low, "ContentType": content_type},
    )
    dict_files["[Content_Types].xml"] = etree.tostring(
        ct_root, xml_declaration=True, encoding="UTF-8", standalone=True
    )


def replace_image_in_docx(
    dict_files: dict[str, bytes],
    root: etree._Element,
    rels_root: etree._Element,
    lpara: list[etree._Element],
    dict_op: dict[str, Any],
    path_base_dir: Path,
) -> dict[str, Any]:
    """Replace an inline figure inside word/media/ with Lanczos-resampled JPEG/PNG and proportional EMU."""
    if "para" in dict_op:
        pno = check_positive_int(dict_op["para"], "replace_images.para")
        if pno > len(lpara):
            fail(f"replace_images.para={pno} exceeds total paragraphs ({len(lpara)}).")
        p_img = lpara[pno - 1]
    elif "caption_anchor" in dict_op:
        cap_anchor = str(dict_op["caption_anchor"])
        p_cap_idx = find_paragraph_index(lpara, cap_anchor)
        p_img = None
        for back in range(1, 5):
            cand_idx = p_cap_idx - back
            if cand_idx < 0:
                break
            if lpara[cand_idx].find(f".//{A}blip") is not None:
                p_img = lpara[cand_idx]
                break
        if p_img is None:
            fail(f"No inline image (<a:blip>) found within 4 paragraphs before caption {cap_anchor!r}.")
    else:
        fail("replace_images entry requires either 'para' or 'caption_anchor'.")

    blip = p_img.find(f".//{A}blip")
    if blip is None:
        fail("Target image paragraph contains no <a:blip> element.")
    rid = blip.attrib.get(f"{R}embed", "")
    rel_el = None
    for el in rels_root:
        if el.attrib.get("Id") == rid:
            rel_el = el
            break
    if rel_el is None:
        fail(f"Image relationship {rid!r} not found in word/_rels/document.xml.rels.")
    old_target = rel_el.attrib.get("Target", "")
    old_zip_key = f"word/{old_target.lstrip('/')}"
    if old_zip_key not in dict_files:
        fail(f"Referenced media entry {old_zip_key!r} missing in .docx archive.")

    raw_img_path = Path(str(dict_op.get("image_path", "")))
    if not raw_img_path.is_absolute():
        cand = (path_base_dir / raw_img_path).resolve()
        path_img = cand if cand.exists() else raw_img_path.resolve()
    else:
        path_img = raw_img_path.resolve()
    if not path_img.exists():
        fail(f"Replacement image not found: {path_img}")

    codec = str(dict_op.get("codec", "jpeg")).strip().lower()
    if codec not in DICT_CODEC_META:
        fail(f"Unsupported image codec {codec!r}; expected one of {sorted(DICT_CODEC_META)}.")
    dict_meta = DICT_CODEC_META[codec]
    dpi = int(dict_op.get("dpi", 300))
    quality = int(dict_op.get("quality", 85))

    # Determine print width: explicit print_width_cm, else preserve existing wp:extent cx
    if "print_width_cm" in dict_op and dict_op["print_width_cm"] is not None:
        print_w_cm = float(dict_op["print_width_cm"])
    else:
        ext_el = p_img.find(f".//{WP}extent")
        if ext_el is None or "cx" not in ext_el.attrib:
            fail("Cannot infer print_width_cm (missing wp:extent cx); specify 'print_width_cm' explicitly.")
        print_w_cm = int(ext_el.attrib["cx"]) / 360000.0

    img = Image.open(path_img)
    if dict_meta["pil_format"] == "JPEG":
        if img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            rgba = img.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[-1])
            img = bg
        else:
            img = img.convert("RGB")
    w_px, h_px = img.size
    print_h_cm = print_w_cm * (h_px / w_px)

    if dpi > 0:
        target_w_px = max(1, round((print_w_cm / 2.54) * dpi))
        target_h_px = max(1, round((print_h_cm / 2.54) * dpi))
        img_out = img.resize((target_w_px, target_h_px), Image.Resampling.LANCZOS)
    else:
        target_w_px, target_h_px = w_px, h_px
        img_out = img

    buf = io.BytesIO()
    if dict_meta["pil_format"] == "JPEG":
        img_out.save(
            buf,
            format="JPEG",
            quality=quality,
            subsampling=0,  # 4:4:4 chroma: prevents color bleeding on thin lines & labels
            optimize=True,
            dpi=(dpi or 300, dpi or 300),
        )
    else:
        img_out.save(buf, format="PNG", optimize=True, dpi=(dpi or 300, dpi or 300))
    new_bytes = buf.getvalue()

    # Handle extension change cleanly in rels and [Content_Types].xml
    old_ext = Path(old_target).suffix.lstrip(".").lower()
    new_ext = dict_meta["ext"]
    if old_ext != new_ext:
        new_target = str(Path(old_target).with_suffix(f".{new_ext}")).replace("\\", "/")
        new_zip_key = f"word/{new_target.lstrip('/')}"
        # Only remove old zip entry if no other relationship points to it
        other_refs = sum(1 for el in rels_root if el is not rel_el and el.attrib.get("Target") == old_target)
        if other_refs == 0 and old_zip_key in dict_files and old_zip_key != new_zip_key:
            del dict_files[old_zip_key]
        rel_el.set("Target", new_target)
        _ensure_content_type_ext(dict_files, new_ext, dict_meta["content_type"])
    else:
        new_zip_key = old_zip_key

    dict_files[new_zip_key] = new_bytes

    cx = round(print_w_cm * 360000)
    cy = round(print_h_cm * 360000)
    for ext in p_img.findall(f".//{WP}extent"):
        ext.set("cx", str(cx))
        ext.set("cy", str(cy))
    for ext in p_img.findall(f".//{A}xfrm/{A}ext"):
        ext.set("cx", str(cx))
        ext.set("cy", str(cy))

    return {
        "zip_key": new_zip_key,
        "width_px": target_w_px,
        "height_px": target_h_px,
        "size_kb": len(new_bytes) // 1024,
        "print_w_cm": print_w_cm,
        "print_h_cm": print_h_cm,
        "codec": dict_meta["pil_format"],
    }


def fix_all_doi_styles(root: etree._Element, rels_root: etree._Element | None) -> int:
    """Enforce #0070C0 blue + single underline on all active http(s) <w:hyperlink> and HYPERLINK fields."""
    dict_http_rids: set[str] = set()
    if rels_root is not None:
        for rel in rels_root:
            tgt = rel.attrib.get("Target", "")
            if tgt.lower().startswith(("http://", "https://")):
                dict_http_rids.add(rel.attrib.get("Id", ""))

    fixed = 0

    def enforce_run_doi_style(r_el: etree._Element) -> bool:
        txt = get_run_text(r_el)
        if not txt.strip():
            return False
        rpr = ensure_rpr(r_el)
        c_el = rpr.find(f"{W}color")
        u_el = rpr.find(f"{W}u")
        need_c = c_el is None or c_el.attrib.get(f"{W}val", "").upper() != DOI_BLUE
        need_u = u_el is None or u_el.attrib.get(f"{W}val", "").lower() != "single"
        if need_c or need_u:
            set_rpr_child(rpr, "color", {f"{W}val": DOI_BLUE})
            set_rpr_child(rpr, "u", {f"{W}val": "single"})
            return True
        return False

    # 1. Native <w:hyperlink r:id="..."> pointing to external http(s) URLs
    for hl in root.iter(f"{W}hyperlink"):
        rid = hl.attrib.get(f"{R}id", "")
        if rid and dict_http_rids and rid not in dict_http_rids:
            continue
        for r_el in hl.iter(f"{W}r"):
            if _is_inside_del(r_el, hl):
                continue
            if enforce_run_doi_style(r_el):
                fixed += 1

    # 2. Complex Word HYPERLINK fields (accumulating split instrText across runs and <w:ins>)
    for p in root.iter(f"{W}p"):
        state = "outside"  # outside | instr | display
        linstr: list[str] = []
        is_http = False
        for r_el in p.iter(f"{W}r"):
            if _is_inside_del(r_el, p):
                continue
            fc = r_el.find(f"{W}fldChar")
            if fc is not None:
                ft = fc.attrib.get(f"{W}fldCharType", "")
                if ft == "begin":
                    state = "instr"
                    linstr = []
                    is_http = False
                elif ft == "separate":
                    full_instr = "".join(linstr)
                    is_http = bool(RE_HYPERLINK_INSTR.search(full_instr))
                    state = "display"
                elif ft == "end":
                    state = "outside"
                    linstr = []
                    is_http = False
                continue
            if state == "instr":
                linstr.append("".join(it.text or "" for it in r_el.findall(f"{W}instrText")))
            elif state == "display" and is_http:
                if enforce_run_doi_style(r_el):
                    fixed += 1
    return fixed


def fix_lnnum_schema(root: etree._Element) -> int:
    """Repair schema-invalid <w:lnNumType w:countBy='0'|w:start='0'> (e.g. inside sectPrChange)."""
    fixed = 0
    for ln in root.iter(f"{W}lnNumType"):
        for attr_local in ("countBy", "start"):
            key = f"{W}{attr_local}"
            raw = ln.attrib.get(key)
            if raw is not None:
                try:
                    if int(raw) < 1:
                        del ln.attrib[key]
                        fixed += 1
                except ValueError:
                    del ln.attrib[key]
                    fixed += 1
    return fixed


def ensure_track_revisions_on(dict_files: dict[str, bytes]) -> None:
    """Enable <w:trackRevisions/> in word/settings.xml in strict CT_Settings XSD order."""
    if "word/settings.xml" not in dict_files:
        return
    sroot = etree.fromstring(dict_files["word/settings.xml"])
    tr = sroot.find(f"{W}trackRevisions")
    if tr is None:
        insert_idx = 0
        for idx, ch in enumerate(sroot):
            if etree.QName(ch).localname in LSETTINGS_BEFORE_TRACK_REV:
                insert_idx = idx + 1
        sroot.insert(insert_idx, etree.Element(f"{W}trackRevisions"))
    else:
        tr.attrib.pop(f"{W}val", None)
    dict_files["word/settings.xml"] = etree.tostring(
        sroot, xml_declaration=True, encoding="UTF-8", standalone=True
    )


def find_paragraph_index(lpara: list[etree._Element], anchor: str) -> int:
    """Return 0-based index of the unique paragraph whose active stream contains anchor."""
    lhit: list[int] = []
    for idx, p in enumerate(lpara):
        s, _ = collect_active_stream(p)
        if anchor in s:
            lhit.append(idx)
    if len(lhit) != 1:
        lhit_1based = [i + 1 for i in lhit]
        fail(f"anchor {anchor[:90]!r} matched {len(lhit)} paragraph(s): {lhit_1based}")
    return lhit[0]


def resolve_paragraph(lpara: list[etree._Element], dict_op: dict[str, Any]) -> tuple[int, etree._Element]:
    """Resolve target paragraph from 'para' (1-based) and/or 'anchor' (unique substring)."""
    has_para = "para" in dict_op and dict_op["para"] is not None
    has_anchor = "anchor" in dict_op and bool(str(dict_op["anchor"]))
    if not has_para and not has_anchor:
        fail(f"Edit entry must specify 'para' and/or 'anchor': {dict_op!r}")
    if has_para:
        pno = check_positive_int(dict_op["para"], "para")
        if pno > len(lpara):
            fail(f"para={pno} exceeds total paragraphs ({len(lpara)}).")
        p_el = lpara[pno - 1]
        if has_anchor:
            s, _ = collect_active_stream(p_el)
            if str(dict_op["anchor"]) not in s:
                fail(f"para={pno} does not contain expected anchor {dict_op['anchor']!r}.")
        return pno, p_el
    idx = find_paragraph_index(lpara, str(dict_op["anchor"]))
    return idx + 1, lpara[idx]


def accept_revisions_by_authors(
    root: etree._Element,
    set_authors: set[str],
    accept_all: bool = False,
    drop_empty_accepted_paras: bool = True,
) -> dict[str, int]:
    """Selectively accept tracked revisions by specified authors while preserving 100% of comments.

    Args:
        root: Parsed word/document.xml root element.
        set_authors: Author names (w:author) whose revisions should be accepted.
        accept_all: If True, accept revisions from every author (still preserving all comments).
        drop_empty_accepted_paras: Remove accidental empty paragraphs whose paragraph-mark
            insertion was just accepted and contain no text, drawings, OLEs, or comments.

    Returns:
        Counts dict for ins_unwrapped, del_removed, pr_change_removed, and blank_para_removed.
    """
    dict_count = {
        "ins_unwrapped": 0,
        "del_removed": 0,
        "pr_change_removed": 0,
        "blank_para_removed": 0,
    }
    if not accept_all and not set_authors:
        return dict_count

    def _matches_author(el: etree._Element) -> bool:
        if accept_all:
            return True
        return el.attrib.get(f"{W}author", "") in set_authors

    lpara_accepted_mark: list[etree._Element] = []

    # 1. Remove deleted content and move-range markers authored by target authors
    for tag in ("del", "moveFrom", "moveFromRangeStart", "moveFromRangeEnd", "moveToRangeStart", "moveToRangeEnd"):
        for el in list(root.iter(f"{W}{tag}")):
            if _matches_author(el):
                parent = el.getparent()
                if parent is not None:
                    parent.remove(el)
                    dict_count["del_removed"] += 1

    # 2. Unwrap insertions and moveTo bottom-up so nested structures lift cleanly
    for tag in ("ins", "moveTo"):
        for el in reversed(list(root.iter(f"{W}{tag}"))):
            if not _matches_author(el):
                continue
            parent = el.getparent()
            if parent is None:
                continue
            grand = parent.getparent()
            if (
                etree.QName(parent).localname == "rPr"
                and grand is not None
                and etree.QName(grand).localname == "pPr"
            ):
                p_owner = grand.getparent()
                parent.remove(el)
                if p_owner is not None and etree.QName(p_owner).localname == "p":
                    lpara_accepted_mark.append(p_owner)
                dict_count["ins_unwrapped"] += 1
                continue
            idx = list(parent).index(el)
            lchild = list(el)
            for k, ch in enumerate(lchild):
                el.remove(ch)
                parent.insert(idx + k, ch)
            parent.remove(el)
            dict_count["ins_unwrapped"] += 1

    # 3. Remove property-change audit records authored by target authors
    for tag in ("rPrChange", "pPrChange", "tblPrChange", "trPrChange", "tcPrChange", "sectPrChange", "tblGridChange"):
        for el in list(root.iter(f"{W}{tag}")):
            if _matches_author(el):
                parent = el.getparent()
                if parent is not None:
                    parent.remove(el)
                    dict_count["pr_change_removed"] += 1

    # 4. Drop accidental blank paragraphs left solely by an accepted Enter key (never drop comments/OLEs/sectPr)
    if drop_empty_accepted_paras and lpara_accepted_mark:
        body = root.find(f"{W}body")
        set_seen: set[etree._Element] = set()
        for p in lpara_accepted_mark:
            if p in set_seen or p.getparent() is not body:
                continue
            set_seen.add(p)
            stream, _ = collect_active_stream(p)
            has_protected = (
                bool(stream.strip())
                or p.find(f".//{W}drawing") is not None
                or p.find(f".//{W}object") is not None
                or p.find(f".//{W}pict") is not None
                or p.find(f".//{W}commentReference") is not None
                or p.find(f".//{W}commentRangeStart") is not None
                or p.find(f".//{W}commentRangeEnd") is not None
                or p.find(f".//{W}sectPr") is not None
                or p.find(f".//{W}del") is not None
                or p.find(f".//{W}ins") is not None
            )
            if not has_protected and body is not None:
                body.remove(p)
                dict_count["blank_para_removed"] += 1

    return dict_count


def strip_run_color(
    root: etree._Element,
    rels_root: etree._Element | None,
    target_hex: str,
    replace_mode: str = "remove",
) -> int:
    """Strip a temporary self-review color (e.g. #7030A0) from runs while protecting external hyperlinks.

    Args:
        root: Parsed word/document.xml root element.
        rels_root: Optional parsed document.xml.rels element.
        target_hex: Normalized 6-digit uppercase hex color to strip.
        replace_mode: One of 'remove' (inherit default color), 'black' (#000000), or 'yellow_highlight'.

    Returns:
        Number of runs updated.
    """
    if replace_mode not in LSTRIP_COLOR_TARGETS:
        fail(f"Unsupported -strip_color_to {replace_mode!r}; choose from {LSTRIP_COLOR_TARGETS}")
    hex_upper = target_hex.upper()
    set_http_rids: set[str] = set()
    if rels_root is not None:
        for rel in rels_root:
            if rel.attrib.get("Target", "").lower().startswith(("http://", "https://")):
                set_http_rids.add(rel.attrib.get("Id", ""))

    # Collect protected runs inside native external <w:hyperlink> or complex HYPERLINK fields
    # Store lxml Elements directly (never id(el), as lxml recycles transient proxy addresses!)
    set_protected_runs: set[etree._Element] = set()
    for hl in root.iter(f"{W}hyperlink"):
        rid = hl.attrib.get(f"{R}id", "")
        if not rid or not set_http_rids or rid in set_http_rids:
            for r_el in hl.iter(f"{W}r"):
                set_protected_runs.add(r_el)
    for p in root.iter(f"{W}p"):
        state = "outside"
        linstr: list[str] = []
        is_http = False
        for r_el in p.iter(f"{W}r"):
            fc = r_el.find(f"{W}fldChar")
            if fc is not None:
                ft = fc.attrib.get(f"{W}fldCharType", "")
                if ft == "begin":
                    state = "instr"
                    linstr = []
                    is_http = False
                elif ft == "separate":
                    is_http = bool(RE_HYPERLINK_INSTR.search("".join(linstr)))
                    state = "display"
                elif ft == "end":
                    state = "outside"
                    linstr = []
                    is_http = False
                continue
            if state == "instr":
                linstr.append("".join(it.text or "" for it in r_el.findall(f"{W}instrText")))
            elif state == "display" and is_http:
                set_protected_runs.add(r_el)

    n_stripped = 0
    for r_el in root.iter(f"{W}r"):
        if r_el in set_protected_runs:
            continue
        rpr = r_el.find(f"{W}rPr")
        if rpr is None:
            continue
        # Strip target color on both active rPr and any nested rPrChange/rPr snapshot
        lrpr_check = [rpr]
        rchg = rpr.find(f"{W}rPrChange")
        if rchg is not None and rchg.find(f"{W}rPr") is not None:
            lrpr_check.append(rchg.find(f"{W}rPr"))
        for rpr_cur in lrpr_check:
            c_el = rpr_cur.find(f"{W}color")
            if c_el is None or c_el.attrib.get(f"{W}val", "").upper() != hex_upper:
                continue
            if replace_mode == "remove":
                remove_rpr_child(rpr_cur, "color")
            elif replace_mode == "black":
                set_rpr_child(rpr_cur, "color", {f"{W}val": "000000"})
            elif replace_mode == "yellow_highlight":
                remove_rpr_child(rpr_cur, "color")
                if rpr_cur is rpr:
                    set_rpr_child(rpr_cur, "highlight", {f"{W}val": "yellow"})
            if rpr_cur is rpr:
                n_stripped += 1
    return n_stripped


def count_integrity_metrics(root: etree._Element, dict_files: dict[str, bytes]) -> dict[str, int]:
    """Snapshot OLE object, comment reference, comments.xml, and embedding binary counts."""
    n_xml_comments = 0
    if "word/comments.xml" in dict_files:
        c_root = etree.fromstring(dict_files["word/comments.xml"])
        n_xml_comments = len(c_root.findall(f"{W}comment"))
    return {
        "ole_objects": sum(1 for _ in root.iter(f"{W}object")),
        "comment_refs": sum(1 for _ in root.iter(f"{W}commentReference")),
        "xml_comments": n_xml_comments,
        "embeddings": sum(1 for name in dict_files if name.startswith("word/embeddings/")),
    }


def _has_word_lock_file(path_docx: Path) -> Path | None:
    """Return matching Word temporary lock file (~$*.docx) if present beside path_docx."""
    if not path_docx.parent.exists():
        return None
    name = path_docx.name
    lcandidate = [path_docx.parent / f"~${name}"]
    if len(name) > 2:
        lcandidate.append(path_docx.parent / f"~${name[2:]}")
    for path_lock in lcandidate:
        if path_lock.exists():
            return path_lock
    return None


def resolve_output_path_with_lock_check(path_output: Path, fallback_on_lock: bool = False) -> Path:
    """Verify path_output is writable (not locked by Word); optionally pick _v2/_v3 fallback."""
    path_lock = _has_word_lock_file(path_output)
    is_locked = path_lock is not None
    if not is_locked and path_output.exists():
        try:
            with open(path_output, "r+b"):
                pass
        except PermissionError:
            is_locked = True
    if not is_locked:
        return path_output
    if not fallback_on_lock:
        fail(
            f"Output file is currently open/locked in Word: {path_output}\n"
            f"   Close it in Word first, or re-run with -fallback_on_lock to save a _v2 copy."
        )
    for ver in range(2, 100):
        path_alt = path_output.with_name(f"{path_output.stem}_v{ver}{path_output.suffix}")
        if _has_word_lock_file(path_alt) is not None:
            continue
        if path_alt.exists():
            try:
                with open(path_alt, "r+b"):
                    pass
            except PermissionError:
                continue
        warn(f"{path_output.name} is open/locked in Word; writing to {path_alt.name} instead.")
        return path_alt
    fail(f"Could not find an unlocked fallback filename near {path_output}.")
    return path_output


def save_docx_archive(path_src: Path, path_dst: Path, dict_files: dict[str, bytes]) -> None:
    """Write updated OOXML package preserving original entry order plus any added files."""
    path_dst.parent.mkdir(parents=True, exist_ok=True)
    lwritten: set[str] = set()
    with zipfile.ZipFile(path_src, "r") as zin, zipfile.ZipFile(
        path_dst, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        for info in zin.infolist():
            if info.filename in dict_files:
                zout.writestr(info.filename, dict_files[info.filename])
                lwritten.add(info.filename)
        for name, data in dict_files.items():
            if name not in lwritten:
                zout.writestr(name, data)


def dump_paragraphs(path_docx: Path, pattern: str = "") -> int:
    """Print 1-based paragraph indices, styles, object counts, and active text previews."""
    if not path_docx.exists():
        fail(f"Input .docx not found: {path_docx}")
    regex = re.compile(pattern, re.IGNORECASE) if pattern.strip() else None
    with zipfile.ZipFile(path_docx, "r") as zf:
        root = etree.fromstring(zf.read("word/document.xml"))
    body = root.find(f"{W}body")
    if body is None:
        fail("word/document.xml missing <w:body>.")
    lpara = list(body.iter(f"{W}p"))
    print(f"================ 📄 Dumping paragraphs: {path_docx.name} (total={len(lpara)})")
    shown = 0
    for idx, p in enumerate(lpara, 1):
        stream, _ = collect_active_stream(p)
        clean_view = stream.replace(ATOMIC_BARRIER, "<OBJ>")
        if regex and not regex.search(clean_view):
            continue
        ppr = p.find(f"{W}pPr")
        pstyle_el = ppr.find(f"{W}pStyle") if ppr is not None else None
        style_name = pstyle_el.attrib.get(f"{W}val", "Normal") if pstyle_el is not None else "Normal"
        n_ole = sum(1 for _ in p.iter(f"{W}object"))
        n_img = sum(1 for _ in p.iter(f"{A}blip"))
        n_cmt = sum(1 for _ in p.iter(f"{W}commentReference"))
        ltag: list[str] = []
        if n_ole:
            ltag.append(f"OLE={n_ole}")
        if n_img:
            ltag.append(f"IMG={n_img}")
        if n_cmt:
            ltag.append(f"CMT={n_cmt}")
        tag_str = f" [{' '.join(ltag)}]" if ltag else ""
        preview = clean_view if len(clean_view) <= 180 else clean_view[:177] + "..."
        print(f"P{idx:03d} ({style_name}){tag_str}: {preview}")
        shown += 1
    print(f"📊 Shown {shown} / {len(lpara)} paragraph(s).")
    return shown


def apply_edits_to_docx(
    path_input: Path,
    path_output: Path | None,
    dict_cfg: dict[str, Any],
    path_base_dir: Path,
    author: str,
    date_iso: str,
    insert_color: str | None,
    fix_doi_styles_flag: bool,
    fix_lnnum_schema_flag: bool,
    enable_track_revisions: bool,
    dry_run: bool = False,
    accept_authors: list[str] | None = None,
    drop_empty_accepted_paras: bool = True,
    strip_color: str | None = None,
    strip_color_to: str = "remove",
    fallback_on_lock: bool = False,
) -> dict[str, Any]:
    """Execute declarative JSON edit operations on a .docx package and verify integrity."""
    if not path_input.exists():
        fail(f"Input .docx not found: {path_input}")
    if not dry_run and path_output is None:
        fail("Missing -output <path.docx> (or pass -dry_run).")

    with zipfile.ZipFile(path_input, "r") as zf:
        dict_files = {name: zf.read(name) for name in zf.namelist()}

    root = etree.fromstring(dict_files["word/document.xml"])
    rels_key = "word/_rels/document.xml.rels"
    rels_root = etree.fromstring(dict_files[rels_key]) if rels_key in dict_files else None
    body = root.find(f"{W}body")
    if body is None:
        fail("word/document.xml missing <w:body>.")

    dict_before = count_integrity_metrics(root, dict_files)

    # 0. Optional selective acceptance of prior author revisions (always preserves 100% of comments)
    laccept = [a.strip() for a in (accept_authors or []) if a.strip()]
    accept_all_flag = "*" in laccept
    set_accept = set(a for a in laccept if a != "*")
    dict_acc = accept_revisions_by_authors(
        root,
        set_authors=set_accept,
        accept_all=accept_all_flag,
        drop_empty_accepted_paras=drop_empty_accepted_paras,
    )
    if laccept:
        print(
            f"  ✅ Accepted revisions for {laccept}: "
            f"ins={dict_acc['ins_unwrapped']}, del={dict_acc['del_removed']}, "
            f"prChange={dict_acc['pr_change_removed']}, blank_paras_dropped={dict_acc['blank_para_removed']} "
            f"(all comments preserved)"
        )

    id_alloc = IdAlloc(root)
    lpara = list(body.iter(f"{W}p"))

    dict_stats: dict[str, Any] = {
        "paragraphs_total": len(lpara),
        "accepted_ins": dict_acc["ins_unwrapped"],
        "accepted_del": dict_acc["del_removed"],
        "accepted_pr_change": dict_acc["pr_change_removed"],
        "accepted_blank_paras": dict_acc["blank_para_removed"],
        "images_replaced": 0,
        "highlights_cleared": 0,
        "replace_entries": 0,
        "replace_word_ops": 0,
        "hyperlinks_inserted": 0,
        "fields_deleted": 0,
        "paragraphs_deleted": 0,
        "underlines_applied": 0,
        "color_runs_stripped": 0,
        "doi_runs_fixed": 0,
        "lnnum_attrs_fixed": 0,
        "dup_ids_fixed": 0,
        "output_path": str(path_output) if path_output else "",
    }

    # 1. Replace inline figures
    for dict_img in dict_cfg.get("replace_images", []):
        if rels_root is None:
            fail("Cannot replace images: word/_rels/document.xml.rels is missing.")
        dict_info = replace_image_in_docx(dict_files, root, rels_root, lpara, dict_img, path_base_dir)
        dict_stats["images_replaced"] += 1
        print(
            f"  ✅ Image replaced ({dict_info['zip_key']}): "
            f"{dict_info['width_px']}x{dict_info['height_px']} px {dict_info['codec']} "
            f"({dict_info['size_kb']} KB), {dict_info['print_w_cm']:.2f}x{dict_info['print_h_cm']:.2f} cm"
        )

    # 2. Clear accidental highlights before text edits clone template rPr
    for dict_hl in dict_cfg.get("clear_highlight", []):
        pno, p_el = resolve_paragraph(lpara, dict_hl)
        cnt = clear_paragraph_highlight(p_el, only_color=str(dict_hl.get("only_color", "")))
        dict_stats["highlights_cleared"] += cnt
        print(f"  ✅ P{pno:03d}: cleared highlight on {cnt} run(s)")

    # 3. Tracked word-level text replacements
    for dict_rep in dict_cfg.get("replace", []):
        pno, p_el = resolve_paragraph(lpara, dict_rep)
        col_use = normalize_color_arg(dict_rep["color"]) if "color" in dict_rep else insert_color
        keep_hl = bool(dict_rep.get("keep_highlight", True))
        n_ops = apply_tracked_replace(
            p_el,
            old_sub=str(dict_rep["old"]),
            new_sub=str(dict_rep["new"]),
            id_alloc=id_alloc,
            author=author,
            date_iso=date_iso,
            color_hex=col_use,
            keep_highlight=keep_hl,
            occurrence=dict_rep.get("occurrence"),
        )
        dict_stats["replace_entries"] += 1
        dict_stats["replace_word_ops"] += n_ops

    # 4. Tracked clickable hyperlinks
    for dict_hl_op in dict_cfg.get("insert_hyperlinks", []):
        if rels_root is None:
            fail("Cannot insert hyperlinks: word/_rels/document.xml.rels is missing.")
        pno, p_el = resolve_paragraph(lpara, dict_hl_op)
        n_hl = insert_tracked_hyperlinks(p_el, rels_root, dict_hl_op, id_alloc, author, date_iso, insert_color)
        dict_stats["hyperlinks_inserted"] += n_hl
        print(f"  ✅ P{pno:03d}: inserted {n_hl} tracked hyperlink(s)")

    # 5. Tracked complex HYPERLINK field deletions
    for dict_fd in dict_cfg.get("delete_fields", []):
        pno, p_el = resolve_paragraph(lpara, dict_fd)
        n_fd = delete_tracked_field(
            p_el,
            url_contains=str(dict_fd["url_contains"]),
            id_alloc=id_alloc,
            author=author,
            date_iso=date_iso,
            prefix=str(dict_fd.get("prefix", "")),
        )
        dict_stats["fields_deleted"] += n_fd
        print(f"  ✅ P{pno:03d}: marked HYPERLINK field matching {dict_fd['url_contains']!r} deleted")

    # 6. Tracked whole-paragraph deletions
    for dict_dp in dict_cfg.get("delete_paragraphs", []):
        pno, p_el = resolve_paragraph(lpara, dict_dp)
        n_dr = delete_paragraph_tracked(p_el, id_alloc, author, date_iso)
        dict_stats["paragraphs_deleted"] += 1
        print(f"  ✅ P{pno:03d}: marked paragraph deleted ({n_dr} run(s) + paragraph mark)")

    # 7. Tracked single underlines (runs after text edits so spans match final wording)
    for dict_ul in dict_cfg.get("underline", []):
        pno, p_el = resolve_paragraph(lpara, dict_ul)
        n_ur = underline_active_range(
            p_el,
            start_marker=str(dict_ul["start"]),
            end_marker=str(dict_ul["end"]),
            id_alloc=id_alloc,
            author=author,
            date_iso=date_iso,
            occurrence=dict_ul.get("occurrence"),
        )
        dict_stats["underlines_applied"] += 1
        if n_ur == 0:
            warn(f"P{pno:03d}: underline range already had single underline on all runs.")

    # 8. Post-passes: optional strip review color, DOI hyperlink style enforcement, lnNumType XSD repair, ID dedup
    if strip_color:
        dict_stats["color_runs_stripped"] = strip_run_color(root, rels_root, strip_color, replace_mode=strip_color_to)
        print(
            f"  ✅ Stripped #{strip_color} from {dict_stats['color_runs_stripped']} run(s) "
            f"(mode={strip_color_to}, hyperlinks protected)"
        )
    if fix_doi_styles_flag:
        dict_stats["doi_runs_fixed"] = fix_all_doi_styles(root, rels_root)
    if fix_lnnum_schema_flag:
        dict_stats["lnnum_attrs_fixed"] = fix_lnnum_schema(root)
    dict_stats["dup_ids_fixed"] = fix_duplicate_revision_ids(root, id_alloc)

    # 9. Structural integrity verification (OLEs, comments.xml & comment references must NEVER be dropped)
    dict_after = count_integrity_metrics(root, dict_files)
    dict_stats["ole_before"] = dict_before["ole_objects"]
    dict_stats["ole_after"] = dict_after["ole_objects"]
    dict_stats["comments_before"] = dict_before["comment_refs"]
    dict_stats["comments_after"] = dict_after["comment_refs"]
    dict_stats["xml_comments_before"] = dict_before["xml_comments"]
    dict_stats["xml_comments_after"] = dict_after["xml_comments"]
    dict_stats["embeddings_before"] = dict_before["embeddings"]
    dict_stats["embeddings_after"] = dict_after["embeddings"]

    if dict_after["ole_objects"] != dict_before["ole_objects"]:
        fail(
            f"MathType OLE count changed unexpectedly: {dict_before['ole_objects']} -> {dict_after['ole_objects']}"
        )
    if dict_after["comment_refs"] < dict_before["comment_refs"]:
        fail(
            f"Comment reference guard triggered: {dict_before['comment_refs']} -> {dict_after['comment_refs']} (comments must never be dropped)"
        )
    if dict_after["xml_comments"] < dict_before["xml_comments"]:
        fail(
            f"comments.xml guard triggered: {dict_before['xml_comments']} -> {dict_after['xml_comments']} (advisor comments must never be deleted)"
        )
    if dict_after["embeddings"] != dict_before["embeddings"]:
        fail(
            f"Embedded binary count changed unexpectedly: {dict_before['embeddings']} -> {dict_after['embeddings']}"
        )

    # Verify zero nested <w:ins> inside <w:ins>
    nested_ins = sum(1 for ins in root.iter(f"{W}ins") if ins.find(f".//{W}ins") is not None)
    if nested_ins > 0:
        fail(f"Schema guard triggered: found {nested_ins} nested <w:ins> element(s).")

    dict_files["word/document.xml"] = etree.tostring(
        root, xml_declaration=True, encoding="UTF-8", standalone=True
    )
    if rels_root is not None:
        dict_files[rels_key] = etree.tostring(
            rels_root, xml_declaration=True, encoding="UTF-8", standalone=True
        )
    if enable_track_revisions:
        ensure_track_revisions_on(dict_files)

    if dry_run:
        print(f"📊 Dry-run complete (no file written): {path_input.name}")
    else:
        assert path_output is not None
        path_final = resolve_output_path_with_lock_check(path_output, fallback_on_lock=fallback_on_lock)
        try:
            save_docx_archive(path_input, path_final, dict_files)
        except PermissionError:
            path_final = resolve_output_path_with_lock_check(path_output, fallback_on_lock=fallback_on_lock)
            save_docx_archive(path_input, path_final, dict_files)
        dict_stats["output_path"] = str(path_final)
        size_mb = path_final.stat().st_size / (1024 * 1024)
        print(f"🎉 Saved tracked .docx: {path_final.name} ({size_mb:.2f} MB)")

    print(
        f"📊 Summary: accepted(ins={dict_stats['accepted_ins']},del={dict_stats['accepted_del']}), "
        f"replace={dict_stats['replace_entries']} ({dict_stats['replace_word_ops']} word-ops), "
        f"hyperlinks={dict_stats['hyperlinks_inserted']}, deleted_fields={dict_stats['fields_deleted']}, "
        f"deleted_paras={dict_stats['paragraphs_deleted']}, underlines={dict_stats['underlines_applied']}, "
        f"images={dict_stats['images_replaced']}, color_stripped={dict_stats['color_runs_stripped']}, "
        f"doi_fixed={dict_stats['doi_runs_fixed']}, lnnum_fixed={dict_stats['lnnum_attrs_fixed']} | "
        f"OLEs={dict_after['ole_objects']}/{dict_before['ole_objects']}, "
        f"comments={dict_after['xml_comments']}/{dict_before['xml_comments']} (refs={dict_after['comment_refs']})"
    )
    return dict_stats


def _build_synthetic_self_test_docx(path_docx: Path, path_img_old: Path) -> None:
    """Create a schema-valid synthetic .docx covering outer w:ins, comments, OLE, fields, highlights, and image."""
    from docx import Document
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.shared import Cm

    doc = Document()

    # P1: Outer <w:ins author="ProfGao"> + real commentRange/commentReference + atomic <w:object>
    p1 = doc.add_paragraph()
    p1.add_run("We observed that ")
    outer_ins = etree.SubElement(
        p1._p,
        f"{W}ins",
        {f"{W}id": "10", f"{W}author": "ProfGao", f"{W}date": "2026-12-20T10:00:00Z"},
    )
    r_prof = etree.SubElement(outer_ins, f"{W}r")
    t_prof = etree.SubElement(r_prof, f"{W}t")
    t_prof.set(f"{XML}space", "preserve")
    t_prof.text = "this methodological error "
    # Comment range + reference right inside sentence
    etree.SubElement(p1._p, f"{W}commentRangeStart", {f"{W}id": "1"})
    p1.add_run("affects ")
    # Atomic <w:object/> placeholder (simulates MathType OLE)
    r_ole = etree.SubElement(p1._p, f"{W}r")
    etree.SubElement(r_ole, f"{W}object")
    p1.add_run(" across all four films.")
    etree.SubElement(p1._p, f"{W}commentRangeEnd", {f"{W}id": "1"})
    r_cref = etree.SubElement(p1._p, f"{W}r")
    etree.SubElement(r_cref, f"{W}commentReference", {f"{W}id": "1"})

    # P2: Broken-style <w:hyperlink> + split-instrText Word HYPERLINK field + removable old field
    p2 = doc.add_paragraph("Previous work () agrees with ")
    # Broken native hyperlink (black, no underline)
    rid_bad = p2.part.relate_to("https://doi.org/10.1038/s41467-025-56047-x", RT.HYPERLINK, is_external=True)
    hl_bad = etree.SubElement(p2._p, f"{W}hyperlink", {f"{R}id": rid_bad})
    r_hl = etree.SubElement(hl_bad, f"{W}r")
    rpr_hl = etree.SubElement(r_hl, f"{W}rPr")
    etree.SubElement(rpr_hl, f"{W}color", {f"{W}val": "000000"})
    t_hl = etree.SubElement(r_hl, f"{W}t")
    t_hl.text = "Nat. Commun. 2025"

    # Split HYPERLINK field (black, no underline, instrText split across an <w:ins>)
    p2.add_run(" and ")
    for ftype in ("begin",):
        rb = etree.SubElement(p2._p, f"{W}r")
        etree.SubElement(rb, f"{W}fldChar", {f"{W}fldCharType": ftype})
    ri1 = etree.SubElement(p2._p, f"{W}r")
    it1 = etree.SubElement(ri1, f"{W}instrText")
    it1.set(f"{XML}space", "preserve")
    it1.text = ' HYPERLINK "https://doi.org/'
    ins_mid = etree.SubElement(
        p2._p,
        f"{W}ins",
        {f"{W}id": "11", f"{W}author": "ProfGao", f"{W}date": "2026-12-20T10:01:00Z"},
    )
    ri2 = etree.SubElement(ins_mid, f"{W}r")
    it2 = etree.SubElement(ri2, f"{W}instrText")
    it2.set(f"{XML}space", "preserve")
    it2.text = '10.1016/j.actamat.2026.122000" '
    rs = etree.SubElement(p2._p, f"{W}r")
    etree.SubElement(rs, f"{W}fldChar", {f"{W}fldCharType": "separate"})
    rd = etree.SubElement(p2._p, f"{W}r")
    td = etree.SubElement(rd, f"{W}t")
    td.text = "Acta Mater. 2026"
    re_el = etree.SubElement(p2._p, f"{W}r")
    etree.SubElement(re_el, f"{W}fldChar", {f"{W}fldCharType": "end"})

    # Old trailing ", <HYPERLINK field>" to test delete_fields
    p2.add_run(", ")
    rb2 = etree.SubElement(p2._p, f"{W}r")
    etree.SubElement(rb2, f"{W}fldChar", {f"{W}fldCharType": "begin"})
    ri3 = etree.SubElement(p2._p, f"{W}r")
    it3 = etree.SubElement(ri3, f"{W}instrText")
    it3.set(f"{XML}space", "preserve")
    it3.text = ' HYPERLINK "https://doi.org/10.1016/j.ultramic.2008.03.005" '
    rs2 = etree.SubElement(p2._p, f"{W}r")
    etree.SubElement(rs2, f"{W}fldChar", {f"{W}fldCharType": "separate"})
    rd2 = etree.SubElement(p2._p, f"{W}r")
    td2 = etree.SubElement(rd2, f"{W}t")
    td2.text = "Reyes-Gasga 2008"
    re2 = etree.SubElement(p2._p, f"{W}r")
    etree.SubElement(re2, f"{W}fldChar", {f"{W}fldCharType": "end"})
    p2.add_run(".")

    # P3: Accidental yellow highlight
    p3 = doc.add_paragraph()
    r_y = p3.add_run("Accidental yellow highlight text.")
    rpr_y = r_y._r.get_or_add_rPr()
    etree.SubElement(rpr_y, f"{W}highlight", {f"{W}val": "yellow"})

    # P4: Inline PNG image + P5 caption
    p4 = doc.add_paragraph()
    p4.add_run().add_picture(str(path_img_old), width=Cm(10.0))
    doc.add_paragraph("Fig. R1. Synthetic test figure caption.")

    # P6: Paragraph to delete (including a hyperlink)
    p6 = doc.add_paragraph("Redundant paragraph to delete with ")
    rid_del = p6.part.relate_to("https://doi.org/10.1021/acs.nanolett.2c00095", RT.HYPERLINK, is_external=True)
    hl_del = etree.SubElement(p6._p, f"{W}hyperlink", {f"{R}id": rid_del})
    r_hd = etree.SubElement(hl_del, f"{W}r")
    rpr_hd = etree.SubElement(r_hd, f"{W}rPr")
    etree.SubElement(rpr_hd, f"{W}color", {f"{W}val": DOI_BLUE})
    etree.SubElement(rpr_hd, f"{W}u", {f"{W}val": "single"})
    t_hd = etree.SubElement(r_hd, f"{W}t")
    t_hd.text = "Nano Lett. 2022"
    p6.add_run(".")

    # Inject schema-invalid <w:lnNumType w:countBy="0" w:start="0"/> inside sectPrChange
    sect_pr = doc.element.body.find(f"{W}sectPr")
    if sect_pr is not None:
        schg = etree.SubElement(
            sect_pr,
            f"{W}sectPrChange",
            {f"{W}id": "12", f"{W}author": "ProfGao", f"{W}date": "2026-12-20T10:02:00Z"},
        )
        old_sect = etree.SubElement(schg, f"{W}sectPr")
        etree.SubElement(old_sect, f"{W}lnNumType", {f"{W}countBy": "0", f"{W}start": "0"})

    doc.save(str(path_docx))

    # Add valid word/comments.xml part + rel + content type so officecli validate passes with 0 errors
    with zipfile.ZipFile(path_docx, "r") as zin:
        dict_files = {name: zin.read(name) for name in zin.namelist()}

    comments_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:comments xmlns:w="{W_NS}">'
        '<w:comment w:id="1" w:author="ProfGao" w:date="2026-12-20T10:00:00Z" w:initials="PG">'
        '<w:p><w:r><w:t>Please revise.</w:t></w:r></w:p>'
        '</w:comment>'
        '</w:comments>'
    ).encode("utf-8")
    dict_files["word/comments.xml"] = comments_xml

    rels_root = etree.fromstring(dict_files["word/_rels/document.xml.rels"])
    max_n = max(
        (int(m.group(1)) for el in rels_root for m in [re.match(r"rId(\d+)$", el.attrib.get("Id", ""))] if m),
        default=0,
    )
    etree.SubElement(
        rels_root,
        f"{REL}Relationship",
        {
            "Id": f"rId{max_n + 1}",
            "Type": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments",
            "Target": "comments.xml",
        },
    )
    dict_files["word/_rels/document.xml.rels"] = etree.tostring(
        rels_root, xml_declaration=True, encoding="UTF-8", standalone=True
    )

    ct_root = etree.fromstring(dict_files["[Content_Types].xml"])
    etree.SubElement(
        ct_root,
        f"{CT}Override",
        {
            "PartName": "/word/comments.xml",
            "ContentType": "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml",
        },
    )
    dict_files["[Content_Types].xml"] = etree.tostring(
        ct_root, xml_declaration=True, encoding="UTF-8", standalone=True
    )
    save_docx_archive(path_docx, path_docx.with_suffix(".tmp.docx"), dict_files)
    path_docx.with_suffix(".tmp.docx").replace(path_docx)


def run_self_test() -> int:
    """Run comprehensive built-in self-test including XSD ordering, check_word_rl, and officecli validate."""
    print("================ ▶️ Running built-in self-test for apply_word_track_changes.py")
    with tempfile.TemporaryDirectory(prefix="apply-tc-test-") as tmp:
        path_tmp = Path(tmp)
        path_img_old = path_tmp / "old_fig.png"
        path_img_new = path_tmp / "new_fig.png"
        Image.new("RGB", (600, 300), (220, 230, 240)).save(path_img_old, format="PNG")
        Image.new("RGBA", (1200, 900), (40, 120, 200, 255)).save(path_img_new, format="PNG")

        path_src = path_tmp / "sample_in.docx"
        path_dst = path_tmp / "sample_out.docx"
        _build_synthetic_self_test_docx(path_src, path_img_old)

        dict_cfg = {
            "replace_images": [
                {
                    "caption_anchor": "Fig. R1. Synthetic test figure caption.",
                    "image_path": str(path_img_new),
                    "print_width_cm": 14.5,
                    "dpi": 300,
                    "codec": "jpeg",
                    "quality": 85,
                }
            ],
            "clear_highlight": [
                {"anchor": "Accidental yellow highlight text.", "only_color": "yellow"}
            ],
            "replace": [
                {
                    "anchor": "this methodological error",
                    "old": "this methodological error affects",
                    "new": "the methodological issue influences",
                },
                {
                    "anchor": "across all four films.",
                    "old": "across all four films.",
                    "new": "for the Au films.",
                },
            ],
            "insert_hyperlinks": [
                {
                    "anchor": "Previous work ()",
                    "after": "Previous work (",
                    "separator": "; ",
                    "links": [
                        {"url": "https://doi.org/10.1038/s41467-025-56047-x", "label": "*Nat. Commun.* 2025"},
                        {"url": "https://doi.org/10.1016/j.actamat.2026.122000", "label": "*Acta Mater.* 2026"},
                    ],
                }
            ],
            "delete_fields": [
                {
                    "anchor": "Previous work (",
                    "url_contains": "ultramic.2008.03.005",
                    "prefix": ", ",
                }
            ],
            "delete_paragraphs": [
                {"anchor": "Redundant paragraph to delete"}
            ],
            "underline": [
                {
                    "anchor": "the methodological issue influences",
                    "start": "We observed that ",
                    "end": "for the Au films.",
                }
            ],
        }

        dict_stats = apply_edits_to_docx(
            path_input=path_src,
            path_output=path_dst,
            dict_cfg=dict_cfg,
            path_base_dir=path_tmp,
            author=DEFAULT_AUTHOR,
            date_iso="2026-12-21T18:00:00Z",
            insert_color=DEFAULT_INSERT_COLOR,
            fix_doi_styles_flag=True,
            fix_lnnum_schema_flag=True,
            enable_track_revisions=True,
            dry_run=False,
        )

        # Verify stats & OOXML invariants
        assert dict_stats["images_replaced"] == 1, dict_stats
        assert dict_stats["highlights_cleared"] == 1, dict_stats
        assert dict_stats["replace_entries"] == 2, dict_stats
        assert dict_stats["hyperlinks_inserted"] == 2, dict_stats
        assert dict_stats["fields_deleted"] == 1, dict_stats
        assert dict_stats["paragraphs_deleted"] == 1, dict_stats
        assert dict_stats["underlines_applied"] == 1, dict_stats
        assert dict_stats["doi_runs_fixed"] == 2, dict_stats
        assert dict_stats["lnnum_attrs_fixed"] == 2, dict_stats
        assert dict_stats["ole_before"] == 1 and dict_stats["ole_after"] == 1, dict_stats
        assert dict_stats["comments_before"] == 1 and dict_stats["comments_after"] == 1, dict_stats

        with zipfile.ZipFile(path_dst, "r") as zf:
            lzip_name = zf.namelist()
            root_out = etree.fromstring(zf.read("word/document.xml"))
            settings_out = etree.fromstring(zf.read("word/settings.xml"))

        # 1. Track revisions enabled
        assert settings_out.find(f"{W}trackRevisions") is not None

        # 2. Zero nested <w:ins> and unique revision w:ids
        assert all(ins.find(f".//{W}ins") is None for ins in root_out.iter(f"{W}ins"))
        lrev_ids = [
            el.attrib.get(f"{W}id")
            for el in root_out.iter()
            if etree.QName(el).localname in LREVISION_TAGS
        ]
        assert len(lrev_ids) == len(set(lrev_ids)), f"Duplicate revision IDs: {lrev_ids}"

        # 3. Strict CT_RPr XSD child order on every <w:rPr>
        for rpr in root_out.iter(f"{W}rPr"):
            parent_loc = etree.QName(rpr.getparent()).localname if rpr.getparent() is not None else ""
            if parent_loc == "pPr":
                # CT_ParaRPr allows ins/del/moveFrom/moveTo before standard CT_RPr
                lchild_loc = [etree.QName(c).localname for c in rpr if etree.QName(c).localname not in LPARA_RPR_LEAD_ORDER]
            else:
                lchild_loc = [etree.QName(c).localname for c in rpr]
            lranks = [DICT_RPR_RANK.get(loc, 999) for loc in lchild_loc]
            assert lranks == sorted(lranks), f"Invalid CT_RPr order: {lchild_loc}"

        # 4. Replaced image switched from .png to .jpg and updated proportional extent (14.5 x 10.875 cm)
        assert any(n.startswith("word/media/") and n.endswith(".jpg") for n in lzip_name), lzip_name
        ext_el = root_out.find(f".//{WP}extent")
        assert ext_el is not None
        assert abs(int(ext_el.attrib["cx"]) - round(14.5 * 360000)) <= 5
        assert abs(int(ext_el.attrib["cy"]) - round(14.5 * 0.75 * 360000)) <= 5

        # 5. lnNumType zero attributes removed
        for ln in root_out.iter(f"{W}lnNumType"):
            assert f"{W}countBy" not in ln.attrib and f"{W}start" not in ln.attrib

        # 6. Active stream of P1 reflects replacements without losing OLE or comment
        lpara_out = list(root_out.find(f"{W}body").iter(f"{W}p"))
        s1, _ = collect_active_stream(lpara_out[0])
        assert s1 == f"We observed that the methodological issue influences {ATOMIC_BARRIER} for the Au films.", repr(s1)
        s2, _ = collect_active_stream(lpara_out[1])
        assert "Nat. Commun. 2025; Acta Mater. 2026" in s2 and "Reyes-Gasga 2008" not in s2, repr(s2)

        # 7. Cross-check hyperlink styles with sibling check_word_rl.py if present
        path_checker = Path(__file__).resolve().parent / "check_word_rl.py"
        if path_checker.exists():
            sys.path.insert(0, str(path_checker.parent))
            import check_word_rl  # type: ignore[import-not-found]

            _, dict_chk = check_word_rl.check_docx_xml(path_dst, check_h2_pagebreak=False)
            assert dict_chk["bad_hyperlinks"] == 0, dict_chk
            assert dict_chk["bad_hyperlink_styles"] == 0, dict_chk
            assert dict_chk["w_position"] == 0, dict_chk
            print("  ✅ Cross-checked with check_word_rl.py (bad_hyperlinks=0, bad_hyperlink_styles=0)")

        # 8. Validate with officecli if available on PATH (disable auto-resident to avoid temp-file lock on Windows)
        officecli_bin = shutil.which("officecli")
        if officecli_bin:
            dict_env = dict(os.environ)
            dict_env["OFFICECLI_NO_AUTO_RESIDENT"] = "1"
            proc = subprocess.run(
                [officecli_bin, "validate", str(path_dst)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=dict_env,
            )
            if proc.returncode != 0:
                fail(f"officecli validate failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
            print(f"  ✅ officecli validate passed: {proc.stdout.strip()}")
        else:
            warn("officecli not found on PATH; skipped OpenXML schema validate step.")

        # 9. Verify -dump_paragraphs helper
        n_dumped = dump_paragraphs(path_dst, pattern="methodological")
        assert n_dumped == 1, n_dumped

        # 10. Verify default author == 'Jun Pei', -accept_authors ProfGao (preserving comments), and -strip_color
        path_advisor = path_tmp / "sample_for_advisor.docx"
        dict_stats_adv = apply_edits_to_docx(
            path_input=path_dst,
            path_output=path_advisor,
            dict_cfg={},
            path_base_dir=path_tmp,
            author=DEFAULT_AUTHOR,
            date_iso="2026-12-21T18:05:00Z",
            insert_color=None,
            fix_doi_styles_flag=True,
            fix_lnnum_schema_flag=True,
            enable_track_revisions=True,
            dry_run=False,
            accept_authors=["ProfGao"],
            strip_color=DEFAULT_INSERT_COLOR,
            strip_color_to="remove",
        )
        assert dict_stats_adv["accepted_ins"] >= 1, dict_stats_adv
        assert dict_stats_adv["color_runs_stripped"] >= 1, dict_stats_adv
        assert dict_stats_adv["comments_after"] == 1 and dict_stats_adv["xml_comments_after"] == 1, dict_stats_adv

        with zipfile.ZipFile(path_advisor, "r") as zf:
            root_adv = etree.fromstring(zf.read("word/document.xml"))
        lrev_auth_adv = {
            el.attrib.get(f"{W}author", "")
            for el in root_adv.iter()
            if etree.QName(el).localname in LREVISION_TAGS
        }
        assert "ProfGao" not in lrev_auth_adv, f"ProfGao revision remained: {lrev_auth_adv}"
        assert lrev_auth_adv == {DEFAULT_AUTHOR}, f"Expected sole author {DEFAULT_AUTHOR!r}, got {lrev_auth_adv}"
        # Zero #7030A0 purple runs remain, while #0070C0 hyperlinks remain intact
        n_purple = sum(
            1 for c in root_adv.iter(f"{W}color") if c.attrib.get(f"{W}val", "").upper() == DEFAULT_INSERT_COLOR
        )
        n_blue = sum(
            1 for c in root_adv.iter(f"{W}color") if c.attrib.get(f"{W}val", "").upper() == DOI_BLUE
        )
        assert n_purple == 0, f"Expected 0 purple runs after strip, found {n_purple}"
        assert n_blue >= 4, f"Expected protected blue DOI runs >= 4, found {n_blue}"
        if officecli_bin:
            proc2 = subprocess.run(
                [officecli_bin, "validate", str(path_advisor)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=dict_env,
            )
            if proc2.returncode != 0:
                fail(f"officecli validate failed on advisor copy: {proc2.stdout}\n{proc2.stderr}")
            print("  ✅ Tested -accept_authors + -strip_color + default author='Jun Pei' + comment preservation")

    print("✅ All apply_word_track_changes.py built-in self-test assertions passed.")
    return 0


def parse_args(largv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments using single-dash underscore convention."""
    parser = argparse.ArgumentParser(
        description="Surgically inject declarative JSON edits as native Word Track Changes into a .docx file."
    )
    parser.add_argument("-input", default="", help="Path to source .docx file.")
    parser.add_argument("-output", default="", help="Path to output tracked .docx file.")
    parser.add_argument("-edits", default="", help="Path to declarative JSON edit specification.")
    parser.add_argument(
        "-mode",
        default="",
        choices=["", "self_review", "for_advisor", "make_baseline"],
        help="Preset workflow mode: self_review (purple), for_advisor (inherit black), or make_baseline.",
    )
    parser.add_argument("-author", default="", help=f"Track Changes w:author (default: {DEFAULT_AUTHOR}).")
    parser.add_argument("-date", default="", help="Track Changes ISO-8601 UTC w:date (default: current UTC).")
    parser.add_argument(
        "-insert_color",
        default="",
        help=f"6-digit hex color for newly inserted runs, or 'inherit' (default: {DEFAULT_INSERT_COLOR}).",
    )
    parser.add_argument(
        "-accept_authors",
        default="",
        help="Comma-separated author names whose revisions are accepted first (e.g. 'Yang Gao' or '*'); comments are always preserved.",
    )
    parser.add_argument(
        "-keep_empty_accepted_paras",
        action="store_true",
        help="Do not drop empty blank paragraphs whose accepted paragraph-mark insertion left an empty line.",
    )
    parser.add_argument(
        "-strip_color",
        default="",
        help="Optional 6-digit hex color to strip from non-hyperlink runs (e.g. '7030A0' before sending to advisor).",
    )
    parser.add_argument(
        "-strip_color_to",
        default="remove",
        choices=list(LSTRIP_COLOR_TARGETS),
        help="How to replace -strip_color: remove (inherit black), black (#000000), or yellow_highlight.",
    )
    parser.add_argument(
        "-fix_doi_styles",
        action="store_true",
        help="Enforce #0070C0 blue + single underline on all http(s) hyperlinks and HYPERLINK fields.",
    )
    parser.add_argument(
        "-fix_lnnum_schema",
        action="store_true",
        help="Repair schema-invalid <w:lnNumType w:countBy='0'|w:start='0'> attributes.",
    )
    parser.add_argument(
        "-no_track_on",
        action="store_true",
        help="Do not force <w:trackRevisions/> in word/settings.xml.",
    )
    parser.add_argument(
        "-fallback_on_lock",
        action="store_true",
        help="If -output is currently locked/open in Word, save to <stem>_v2.docx instead of failing.",
    )
    parser.add_argument(
        "-dump_paragraphs",
        action="store_true",
        help="Inspect 1-based paragraph indices, styles, and active text, then exit.",
    )
    parser.add_argument(
        "-filter",
        default="",
        help="Optional case-insensitive regex filter for -dump_paragraphs.",
    )
    parser.add_argument(
        "-dry_run",
        action="store_true",
        help="Run all edits and integrity checks in memory without writing -output.",
    )
    parser.add_argument(
        "-self_test",
        action="store_true",
        help="Run built-in end-to-end self-test and exit.",
    )
    return parser.parse_args(largv)


def main(largv: list[str] | None = None) -> None:
    """Orchestrate CLI validation, preparation, and tracked-changes injection."""
    ### check
    args = parse_args(largv)
    if args.self_test:
        raise SystemExit(run_self_test())
    if not args.input.strip():
        fail("Missing -input <file.docx> (or pass -self_test).")
    path_input = Path(args.input).resolve()
    if not path_input.exists():
        fail(f"Input .docx does not exist: {path_input}")
    if args.dump_paragraphs:
        dump_paragraphs(path_input, pattern=args.filter)
        return
    if not args.dry_run and not args.output.strip():
        fail("Missing -output <file.docx> (or pass -dry_run / -dump_paragraphs).")
    ### check to here

    ### prepare
    dict_cfg: dict[str, Any] = {}
    path_base_dir = path_input.parent
    if args.edits.strip():
        path_edits = Path(args.edits).resolve()
        if not path_edits.exists():
            fail(f"Edits JSON not found: {path_edits}")
        try:
            dict_cfg = json.loads(path_edits.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            fail(f"Invalid JSON in {path_edits}: {exc}")
        if not isinstance(dict_cfg, dict):
            fail("Top-level JSON structure in -edits must be an object.")
        path_base_dir = path_edits.parent

    dict_opt = dict_cfg.get("options", {}) if isinstance(dict_cfg.get("options"), dict) else {}
    mode_name = args.mode.strip() or str(dict_opt.get("mode", "")).strip()
    if mode_name and mode_name not in DICT_MODE_PRESETS:
        fail(f"Unknown -mode {mode_name!r}; expected one of {list(DICT_MODE_PRESETS.keys())}")
    dict_preset = DICT_MODE_PRESETS.get(mode_name, {})

    author = args.author.strip() or str(dict_opt.get("author", DEFAULT_AUTHOR)).strip() or DEFAULT_AUTHOR
    date_iso = args.date.strip() or str(dict_opt.get("date", "")).strip() or get_utc_now_iso()

    if args.insert_color.strip():
        insert_color = normalize_color_arg(args.insert_color.strip())
    elif "insert_color" in dict_opt:
        raw_opt_c = dict_opt["insert_color"]
        insert_color = normalize_color_arg(str(raw_opt_c) if raw_opt_c is not None else None)
    elif mode_name:
        insert_color = dict_preset["insert_color"]
    else:
        insert_color = DEFAULT_INSERT_COLOR

    raw_accept = args.accept_authors.strip()
    if raw_accept:
        laccept_authors = [s.strip() for s in raw_accept.split(",") if s.strip()]
    elif isinstance(dict_opt.get("accept_authors"), list):
        laccept_authors = [str(s).strip() for s in dict_opt["accept_authors"] if str(s).strip()]
    elif isinstance(dict_opt.get("accept_authors"), str) and dict_opt["accept_authors"].strip():
        laccept_authors = [s.strip() for s in dict_opt["accept_authors"].split(",") if s.strip()]
    else:
        laccept_authors = []

    raw_strip = args.strip_color.strip() or str(dict_opt.get("strip_color", "")).strip()
    strip_color = normalize_color_arg(raw_strip) if raw_strip else None
    strip_color_to = args.strip_color_to or str(dict_opt.get("strip_color_to", "remove"))

    fix_doi_flag = bool(args.fix_doi_styles or dict_opt.get("fix_doi_styles", dict_preset.get("fix_doi_styles", False)))
    fix_lnnum_flag = bool(
        args.fix_lnnum_schema or dict_opt.get("fix_lnnum_schema", dict_preset.get("fix_lnnum_schema", False))
    )
    default_track = dict_preset.get("enable_track_revisions", True)
    enable_track = (not args.no_track_on) and bool(dict_opt.get("enable_track_revisions", default_track))
    path_output = Path(args.output).resolve() if args.output.strip() else None

    print(f"================ ▶️ Applying Word Track Changes: {path_input.name}")
    print(
        f"📍 Config: mode={mode_name or 'custom'}, author={author!r}, insert_color={insert_color or 'inherit'}, "
        f"accept_authors={laccept_authors}, strip_color={strip_color or 'none'}({strip_color_to}), "
        f"fix_doi_styles={fix_doi_flag}, fix_lnnum_schema={fix_lnnum_flag}, dry_run={args.dry_run}"
    )
    ### prepare to here

    ### main
    apply_edits_to_docx(
        path_input=path_input,
        path_output=path_output,
        dict_cfg=dict_cfg,
        path_base_dir=path_base_dir,
        author=author,
        date_iso=date_iso,
        insert_color=insert_color,
        fix_doi_styles_flag=fix_doi_flag,
        fix_lnnum_schema_flag=fix_lnnum_flag,
        enable_track_revisions=enable_track,
        dry_run=args.dry_run,
        accept_authors=laccept_authors,
        drop_empty_accepted_paras=not args.keep_empty_accepted_paras,
        strip_color=strip_color,
        strip_color_to=strip_color_to,
        fallback_on_lock=args.fallback_on_lock,
    )
    ### main to here


# Manual test scenarios (uncomment one to run inside an IDE)
# test_args_self = ["-self_test"]
# test_args_baseline = [
#     "-input", "Response_Letter_from_advisor.docx",
#     "-output", "Response_Letter_baseline_after_advisor.docx",
#     "-mode", "make_baseline",
#     "-accept_authors", "Yang Gao",
# ]
# test_args_self_review = [
#     "-input", "Response_Letter_prev_round.docx",
#     "-output", "Response_Letter_self_review.docx",
#     "-edits", "edits_round.json",
#     "-mode", "self_review",
# ]
# test_args_advisor = [
#     "-input", "Response_Letter_baseline_after_advisor.docx",
#     "-output", "Response_Letter_for_advisor.docx",
#     "-edits", "edits_cumulative.json",
#     "-mode", "for_advisor",
# ]

if __name__ == "__main__":
    main()
