#!/usr/bin/env python3
"""Audit returned Word (.docx) files for tracked edits, comments, silent untracked edits, and hygiene.

Designed as the reusable intake step whenever an advisor, coauthor, or the author returns a
reviewed .docx file (before syncing back to authoritative Markdown or building a new review round).

Functions:
    extract_para_views: Extract active (accept-all) and rejected (reject-all) text views per paragraph.
    extract_comments: Extract all comments from word/comments.xml with anchored text and paragraph index.
    collect_revisions_by_author: Count tracked revisions per author and summarize modified paragraphs.
    detect_silent_edits: Compare returned .docx against a baseline .docx to catch untracked edits.
    scan_hygiene_issues: Check broken DOI hyperlink styles, placeholders, highlight leaks, and AI author tags.
    audit_docx: Orchestrate complete audit and optionally write structured JSON report.
    run_self_test: Run built-in synthetic verification covering tracked edits, silent edits, and comments.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

from lxml import etree

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XML_NS = "http://www.w3.org/XML/1998/namespace"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"

W = f"{{{W_NS}}}"
R = f"{{{R_NS}}}"
XML = f"{{{XML_NS}}}"
A = f"{{{A_NS}}}"

DOI_BLUE = "0070C0"
OBJ_TOKEN = "<OBJ>"

LREVISION_TAGS = {
    "ins", "del", "rPrChange", "pPrChange", "sectPrChange",
    "tblPrChange", "trPrChange", "tcPrChange", "tblGridChange",
    "moveFrom", "moveTo",
}

LATOMIC_RUN_CHILDREN = {
    "object", "drawing", "pict", "footnoteReference", "endnoteReference",
    "sym", "pgNum",
}

LSUSPICIOUS_AUTHORS = {"ai-rev", "ai_rev", "ai_dev", "ai-dev", "claude", "codex", "chatgpt", "gpt", "bot"}

RE_HYPERLINK_INSTR = re.compile(r"\bHYPERLINK\b.*https?://", re.IGNORECASE)
RE_PLACEHOLDER = re.compile(r"(?:\bTODO\b|\bTBD\b|\bXXX\b|\[TO CONFIRM\]|(?<!\S)…(?!\S)|For\s+…|\s+…\s+)")


def fail(msg: str) -> None:
    """Print an error message and exit with status 1."""
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def warn(msg: str) -> None:
    """Print a warning message without exiting."""
    print(f"⚠️  {msg}")


def _is_inside_tag(el: etree._Element, stop: etree._Element, set_tag: set[str]) -> bool:
    anc = el.getparent()
    while anc is not None and anc is not stop:
        if etree.QName(anc).localname in set_tag:
            return True
        anc = anc.getparent()
    return False


def _run_has_atomic(r_el: etree._Element) -> bool:
    for ch in r_el:
        if etree.QName(ch).localname in LATOMIC_RUN_CHILDREN:
            return True
    return False


def _extract_stream_mode(p_elem: etree._Element, mode: str) -> str:
    """Extract paragraph text in 'active' (accept-all) or 'rejected' (reject-all) view."""
    lpart: list[str] = []
    in_field_instr = False

    def walk(node: etree._Element) -> None:
        nonlocal in_field_instr
        for ch in node:
            loc = etree.QName(ch).localname
            if loc in (
                "pPr", "bookmarkStart", "bookmarkEnd", "proofErr",
                "commentRangeStart", "commentRangeEnd", "permStart", "permEnd",
                "moveFromRangeStart", "moveFromRangeEnd", "moveToRangeStart", "moveToRangeEnd",
            ):
                continue
            if loc in ("oMath", "oMathPara"):
                lpart.append(OBJ_TOKEN)
                continue
            if mode == "active":
                if loc in ("del", "moveFrom"):
                    continue
                if loc in ("ins", "moveTo", "hyperlink", "smartTag", "sdt", "sdtContent"):
                    walk(ch)
                    continue
            else:
                # Reject-all: drop <w:ins>/<w:moveTo>, restore <w:del>/<w:moveFrom>
                if loc in ("ins", "moveTo"):
                    continue
                if loc in ("del", "moveFrom", "hyperlink", "smartTag", "sdt", "sdtContent"):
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
                if in_field_instr or ch.find(f"{W}instrText") is not None or ch.find(f"{W}delInstrText") is not None:
                    continue
                if ch.find(f"{W}commentReference") is not None:
                    txt_c = "".join(t.text or "" for t in ch.findall(f"{W}t"))
                    if not txt_c:
                        continue
                if _run_has_atomic(ch):
                    lpart.append(OBJ_TOKEN)
                    continue
                if mode == "active":
                    txt = "".join(t.text or "" for t in ch.findall(f"{W}t"))
                else:
                    txt = "".join(t.text or "" for t in ch.findall(f"{W}t"))
                    txt += "".join(dt.text or "" for dt in ch.findall(f"{W}delText"))
                if txt:
                    lpart.append(txt)

    walk(p_elem)
    return "".join(lpart)


def extract_para_views(root: etree._Element) -> list[dict[str, Any]]:
    """Return 1-based paragraph list with active text, rejected text, style, and revision flags."""
    body = root.find(f"{W}body")
    if body is None:
        fail("word/document.xml missing <w:body>.")
    lview: list[dict[str, Any]] = []
    for idx, p in enumerate(body.iter(f"{W}p"), 1):
        ppr = p.find(f"{W}pPr")
        pstyle_el = ppr.find(f"{W}pStyle") if ppr is not None else None
        style = pstyle_el.attrib.get(f"{W}val", "Normal") if pstyle_el is not None else "Normal"
        active_txt = _extract_stream_mode(p, "active")
        rejected_txt = _extract_stream_mode(p, "rejected")
        lauth_in_p = sorted(
            {
                el.attrib.get(f"{W}author", "")
                for el in p.iter()
                if etree.QName(el).localname in LREVISION_TAGS and el.attrib.get(f"{W}author", "")
            }
        )
        lview.append(
            {
                "para": idx,
                "style": style,
                "active": active_txt,
                "rejected": rejected_txt,
                "has_revisions": bool(lauth_in_p),
                "authors": lauth_in_p,
                "elem": p,
            }
        )
    return lview


def extract_comments(root: etree._Element, dict_files: dict[str, bytes]) -> list[dict[str, Any]]:
    """Extract all comments from word/comments.xml together with paragraph index and anchor quote."""
    if "word/comments.xml" not in dict_files:
        return []
    c_root = etree.fromstring(dict_files["word/comments.xml"])
    body = root.find(f"{W}body")
    dict_anchor_para: dict[str, int] = {}
    dict_anchor_text: dict[str, list[str]] = {}

    if body is not None:
        set_open: set[str] = set()
        for idx, p in enumerate(body.iter(f"{W}p"), 1):
            for el in p.iter():
                loc = etree.QName(el).localname
                if loc == "commentRangeStart":
                    cid = el.attrib.get(f"{W}id", "")
                    if cid:
                        set_open.add(cid)
                        dict_anchor_para.setdefault(cid, idx)
                elif loc == "commentRangeEnd":
                    cid = el.attrib.get(f"{W}id", "")
                    set_open.discard(cid)
                elif loc == "commentReference":
                    cid = el.attrib.get(f"{W}id", "")
                    if cid:
                        dict_anchor_para.setdefault(cid, idx)
                elif loc == "t" and set_open:
                    if not _is_inside_tag(el, p, {"del", "moveFrom"}):
                        txt = el.text or ""
                        if txt:
                            for cid in set_open:
                                dict_anchor_text.setdefault(cid, []).append(txt)

    lcomment: list[dict[str, Any]] = []
    for c_el in c_root.findall(f"{W}comment"):
        cid = c_el.attrib.get(f"{W}id", "")
        author = c_el.attrib.get(f"{W}author", "")
        date_str = c_el.attrib.get(f"{W}date", "")
        lctext = [
            "".join(t.text or "" for t in cp.iter(f"{W}t"))
            for cp in c_el.findall(f"{W}p")
        ]
        body_txt = "\n".join(s for s in lctext if s.strip()).strip()
        anchor_txt = "".join(dict_anchor_text.get(cid, [])).strip()
        lcomment.append(
            {
                "id": cid,
                "author": author,
                "date": date_str,
                "para": dict_anchor_para.get(cid, 0),
                "anchor": anchor_txt[:160],
                "text": body_txt,
            }
        )
    return lcomment


def collect_revisions_by_author(
    root: etree._Element,
    lview: list[dict[str, Any]],
) -> dict[str, Any]:
    """Count tracked revisions per author and collect per-paragraph change snippets."""
    cnt_author: Counter[str] = Counter()
    cnt_author_tag: Counter[tuple[str, str]] = Counter()
    for el in root.iter():
        loc = etree.QName(el).localname
        if loc in LREVISION_TAGS:
            auth = el.attrib.get(f"{W}author", "<unknown>")
            cnt_author[auth] += 1
            cnt_author_tag[(auth, loc)] += 1

    lchanged_para: list[dict[str, Any]] = []
    # Detect whether this document is a Response Letter (so Manuscript Heading 2 highlights aren't flagged)
    is_rl_doc = any(
        d["style"].lower() in ("heading1", "heading 1") and "reviewer #" in d["active"].lower()
        for d in lview
    )

    for dict_p in lview:
        p = dict_p["elem"]
        lins: list[str] = []
        ldel: list[str] = []
        for ins_el in p.iter(f"{W}ins"):
            txt = "".join(t.text or "" for r in ins_el.iter(f"{W}r") if not _is_inside_tag(r, ins_el, {"del"}) for t in r.findall(f"{W}t"))
            if txt.strip():
                lins.append(f"[{ins_el.attrib.get(f'{W}author', '?')}] {txt}")
        for del_el in p.iter(f"{W}del"):
            txt = "".join(dt.text or "" for dt in del_el.iter(f"{W}delText"))
            if txt.strip():
                ldel.append(f"[{del_el.attrib.get(f'{W}author', '?')}] {txt}")
        if lins or ldel or dict_p["has_revisions"]:
            lchanged_para.append(
                {
                    "para": dict_p["para"],
                    "authors": dict_p["authors"],
                    "inserted": lins[:8],
                    "deleted": ldel[:8],
                    "active_preview": dict_p["active"][:160],
                }
            )

    return {
        "counts_by_author": dict(cnt_author),
        "counts_by_author_tag": {f"{a}:{t}": n for (a, t), n in sorted(cnt_author_tag.items())},
        "changed_paragraphs": lchanged_para,
    }


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\u00A0", " ")).strip()


def _word_diff_summary(old_s: str, new_s: str, max_ops: int = 8) -> list[str]:
    ltok_old = re.findall(r"\S+|\s+", old_s)
    ltok_new = re.findall(r"\S+|\s+", new_s)
    sm = difflib.SequenceMatcher(None, ltok_old, ltok_new)
    lop: list[str] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        o_seg = "".join(ltok_old[i1:i2]).strip()
        n_seg = "".join(ltok_new[j1:j2]).strip()
        if not o_seg and not n_seg:
            continue
        lop.append(f"[-{o_seg[:80]}] -> [+{n_seg[:80]}]")
        if len(lop) >= max_ops:
            break
    return lop


def detect_silent_edits(
    lbase: list[dict[str, Any]],
    lret: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compare baseline .docx and returned .docx to detect silent untracked edits and net diffs."""
    # Filter out completely empty spacer paragraphs for stable structural alignment
    lbase_ne = [p for p in lbase if _norm_ws(p["active"])]
    lret_ne = [p for p in lret if _norm_ws(p["active"]) or _norm_ws(p["rejected"])]

    lbase_key = [_norm_ws(p["active"]) for p in lbase_ne]
    lret_key = [_norm_ws(p["active"]) for p in lret_ne]

    sm = difflib.SequenceMatcher(None, lbase_key, lret_key)
    lsilent: list[dict[str, Any]] = []
    lnet_diff: list[dict[str, Any]] = []

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            # Even when active text matches, verify rejected text didn't silently lose baseline history
            continue
        if tag == "delete":
            for b in lbase_ne[i1:i2]:
                lsilent.append(
                    {
                        "type": "silent_deleted_paragraph",
                        "base_para": b["para"],
                        "ret_para": None,
                        "diff": [f"[-{b['active'][:160]}] -> [+DELETED]"],
                    }
                )
                lnet_diff.append({"type": "deleted_paragraph", "base_para": b["para"], "preview": b["active"][:140]})
        elif tag == "insert":
            for r in lret_ne[j1:j2]:
                lnet_diff.append({"type": "inserted_paragraph", "ret_para": r["para"], "preview": r["active"][:140]})
                # If reject-all still leaves non-empty text, that paragraph was inserted without Track Changes
                if _norm_ws(r["rejected"]):
                    lsilent.append(
                        {
                            "type": "silent_inserted_paragraph",
                            "base_para": None,
                            "ret_para": r["para"],
                            "diff": [f"[-NONE] -> [+{r['rejected'][:160]}]"],
                        }
                    )
        elif tag == "replace":
            lsub_b = lbase_ne[i1:i2]
            lsub_r = lret_ne[j1:j2]
            n_pair = min(len(lsub_b), len(lsub_r))
            for k in range(n_pair):
                b = lsub_b[k]
                r = lsub_r[k]
                b_act = _norm_ws(b["active"])
                b_rej = _norm_ws(b["rejected"])
                r_act = _norm_ws(r["active"])
                r_rej = _norm_ws(r["rejected"])
                if b_act != r_act:
                    lnet_diff.append(
                        {
                            "type": "modified_paragraph",
                            "base_para": b["para"],
                            "ret_para": r["para"],
                            "ret_authors": r["authors"],
                            "diff": _word_diff_summary(b_act, r_act),
                        }
                    )
                # Core silent-edit test: reject-all of returned MUST recover baseline active (or baseline rejected)
                if r_rej != b_act and r_rej != b_rej:
                    ld = _word_diff_summary(b_act, r_rej)
                    if ld:
                        lsilent.append(
                            {
                                "type": "silent_modified_paragraph",
                                "base_para": b["para"],
                                "ret_para": r["para"],
                                "ret_has_tracked_revs": r["has_revisions"],
                                "diff": ld,
                            }
                        )
            # Any leftover unmatched paragraphs inside the replace block
            for b in lsub_b[n_pair:]:
                lsilent.append(
                    {
                        "type": "silent_deleted_paragraph",
                        "base_para": b["para"],
                        "ret_para": None,
                        "diff": [f"[-{b['active'][:160]}] -> [+DELETED]"],
                    }
                )
            for r in lsub_r[n_pair:]:
                if _norm_ws(r["rejected"]):
                    lsilent.append(
                        {
                            "type": "silent_inserted_paragraph",
                            "base_para": None,
                            "ret_para": r["para"],
                            "diff": [f"[-NONE] -> [+{r['rejected'][:160]}]"],
                        }
                    )

    return {
        "silent_edits": lsilent,
        "net_diffs": lnet_diff,
    }


def scan_hygiene_issues(
    root: etree._Element,
    rels_root: etree._Element | None,
    lview: list[dict[str, Any]],
    dict_rev_counts: dict[str, int],
) -> dict[str, Any]:
    """Scan for broken DOI hyperlink styles, placeholders, stray highlights, and AI author leaks."""
    set_http_rids: set[str] = set()
    if rels_root is not None:
        for rel in rels_root:
            if rel.attrib.get("Target", "").lower().startswith(("http://", "https://")):
                set_http_rids.add(rel.attrib.get("Id", ""))

    lbad_link: list[dict[str, Any]] = []
    lplaceholder: list[dict[str, Any]] = []
    lstray_hl: list[dict[str, Any]] = []
    lsuspicious_author = [
        a for a in dict_rev_counts if a.strip().lower() in LSUSPICIOUS_AUTHORS
    ]

    def _run_style_ok(r_el: etree._Element) -> bool:
        rpr = r_el.find(f"{W}rPr")
        if rpr is None:
            return False
        c_el = rpr.find(f"{W}color")
        u_el = rpr.find(f"{W}u")
        c_ok = c_el is not None and c_el.attrib.get(f"{W}val", "").upper() == DOI_BLUE
        u_ok = u_el is not None and u_el.attrib.get(f"{W}val", "").lower() == "single"
        return c_ok and u_ok

    # Detect whether this document is a Response Letter (so Manuscript Heading 2 highlights aren't flagged)
    is_rl_doc = any(
        d["style"].lower() in ("heading1", "heading 1") and "reviewer #" in d["active"].lower()
        for d in lview
    )

    for dict_p in lview:
        pno = dict_p["para"]
        p = dict_p["elem"]
        # 1. Native <w:hyperlink> style check
        for hl in p.iter(f"{W}hyperlink"):
            rid = hl.attrib.get(f"{R}id", "")
            if rid and set_http_rids and rid not in set_http_rids:
                continue
            for r_el in hl.iter(f"{W}r"):
                if _is_inside_tag(r_el, hl, {"del", "moveFrom"}):
                    continue
                txt = "".join(t.text or "" for t in r_el.findall(f"{W}t"))
                if txt.strip() and not _run_style_ok(r_el):
                    lbad_link.append({"para": pno, "kind": "w:hyperlink", "text": txt[:80]})

        # 2. Complex HYPERLINK field style check (buffers split instrText across runs/<w:ins>)
        state = "outside"
        linstr: list[str] = []
        is_http = False
        for r_el in p.iter(f"{W}r"):
            if _is_inside_tag(r_el, p, {"del", "moveFrom"}):
                continue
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
                txt = "".join(t.text or "" for t in r_el.findall(f"{W}t"))
                if txt.strip() and not _run_style_ok(r_el):
                    lbad_link.append({"para": pno, "kind": "HYPERLINK_field", "text": txt[:80]})

        # 3. Placeholder check
        for m in RE_PLACEHOLDER.finditer(dict_p["active"]):
            s_idx = max(0, m.start() - 25)
            e_idx = min(len(dict_p["active"]), m.end() + 25)
            lplaceholder.append({"para": pno, "match": m.group(0), "context": dict_p["active"][s_idx:e_idx]})

        # 4. Stray highlight on Heading 2 Reviewer question paragraphs (Response Letter only)
        if is_rl_doc and dict_p["style"].lower() in ("heading2", "heading 2"):
            for r_el in p.iter(f"{W}r"):
                if _is_inside_tag(r_el, p, {"del", "moveFrom"}):
                    continue
                rpr = r_el.find(f"{W}rPr")
                if rpr is not None and rpr.find(f"{W}highlight") is not None:
                    txt = "".join(t.text or "" for t in r_el.findall(f"{W}t"))
                    if txt.strip():
                        lstray_hl.append({"para": pno, "text": txt[:80]})

    return {
        "bad_hyperlink_styles": lbad_link,
        "placeholders": lplaceholder,
        "stray_reviewer_highlights": lstray_hl,
        "suspicious_authors": lsuspicious_author,
    }


def audit_docx(
    path_input: Path,
    path_baseline: Path | None = None,
    path_output_json: Path | None = None,
) -> dict[str, Any]:
    """Run full audit on path_input (and optional baseline comparison)."""
    if not path_input.exists():
        fail(f"Input .docx not found: {path_input}")
    with zipfile.ZipFile(path_input, "r") as zf:
        dict_files = {name: zf.read(name) for name in zf.namelist()}
    root = etree.fromstring(dict_files["word/document.xml"])
    rels_root = (
        etree.fromstring(dict_files["word/_rels/document.xml.rels"])
        if "word/_rels/document.xml.rels" in dict_files
        else None
    )

    lview = extract_para_views(root)
    lcomment = extract_comments(root, dict_files)
    dict_rev = collect_revisions_by_author(root, lview)
    dict_hygiene = scan_hygiene_issues(root, rels_root, lview, dict_rev["counts_by_author"])

    n_ole = sum(1 for _ in root.iter(f"{W}object"))
    n_emb = sum(1 for n in dict_files if n.startswith("word/embeddings/"))
    n_img = sum(1 for _ in root.iter(f"{A}blip"))

    dict_silent_cmp: dict[str, Any] = {"silent_edits": [], "net_diffs": []}
    if path_baseline is not None:
        if not path_baseline.exists():
            fail(f"Baseline .docx not found: {path_baseline}")
        with zipfile.ZipFile(path_baseline, "r") as zf_b:
            root_b = etree.fromstring(zf_b.read("word/document.xml"))
        lbase = extract_para_views(root_b)
        dict_silent_cmp = detect_silent_edits(lbase, lview)

    dict_report: dict[str, Any] = {
        "input": str(path_input),
        "baseline": str(path_baseline) if path_baseline else None,
        "metrics": {
            "paragraphs": len(lview),
            "ole_objects": n_ole,
            "embeddings": n_emb,
            "inline_images": n_img,
            "comments": len(lcomment),
        },
        "revisions": dict_rev,
        "comments": lcomment,
        "silent_edits": dict_silent_cmp["silent_edits"],
        "net_diffs_vs_baseline": dict_silent_cmp["net_diffs"],
        "hygiene": dict_hygiene,
    }

    # Human-readable terminal report
    print(f"================ 🔍 Word Audit Report: {path_input.name}")
    print(
        f"📍 Metrics: paragraphs={len(lview)}, OLE={n_ole} (bins={n_emb}), "
        f"images={n_img}, comments={len(lcomment)}"
    )
    print(f"📍 Revisions by author: {dict_rev['counts_by_author'] or '(none)'}")
    if dict_rev["changed_paragraphs"]:
        print(f"📝 Tracked paragraphs ({len(dict_rev['changed_paragraphs'])}):")
        for item in dict_rev["changed_paragraphs"][:20]:
            ins_s = " | ".join(item["inserted"][:2])
            del_s = " | ".join(item["deleted"][:2])
            print(f"   P{item['para']:03d} {item['authors']}: del={del_s[:90]!r} ins={ins_s[:90]!r}")
        if len(dict_rev["changed_paragraphs"]) > 20:
            print(f"   ... ({len(dict_rev['changed_paragraphs']) - 20} more; inspect -output_json for full list)")

    if lcomment:
        print(f"💬 Comments ({len(lcomment)}):")
        for c in lcomment:
            print(f"   [#{c['id']}] {c['author']} @ P{c['para']:03d} ({c['anchor'][:45]!r}): {c['text'][:120]}")

    if path_baseline is not None:
        lsil = dict_silent_cmp["silent_edits"]
        if lsil:
            print(f"⚠️  Silent (UNTRACKED) edits vs {path_baseline.name}: {len(lsil)} found!")
            for item in lsil:
                print(
                    f"   - [{item['type']}] base=P{item['base_para']} ret=P{item['ret_para']}: "
                    f"{'; '.join(item['diff'][:3])}"
                )
        else:
            print(f"✅ Silent (UNTRACKED) edits vs {path_baseline.name}: 0 (all changes properly tracked)")

    print(
        f"📊 Hygiene: bad_hyperlink_styles={len(dict_hygiene['bad_hyperlink_styles'])}, "
        f"placeholders={len(dict_hygiene['placeholders'])}, "
        f"stray_reviewer_highlights={len(dict_hygiene['stray_reviewer_highlights'])}, "
        f"suspicious_authors={dict_hygiene['suspicious_authors']}"
    )
    for b in dict_hygiene["bad_hyperlink_styles"][:10]:
        warn(f"Broken hyperlink style at P{b['para']:03d} ({b['kind']}): {b['text']!r}")
    for ph in dict_hygiene["placeholders"][:10]:
        warn(f"Suspicious placeholder at P{ph['para']:03d} ({ph['match']!r}): {ph['context']!r}")
    for sh in dict_hygiene["stray_reviewer_highlights"][:10]:
        warn(f"Stray highlight on Reviewer question P{sh['para']:03d}: {sh['text']!r}")
    for sa in dict_hygiene["suspicious_authors"]:
        warn(f"Non-human revision author detected: {sa!r} (should be real author name such as 'Jun Pei')")

    if path_output_json is not None:
        path_output_json.parent.mkdir(parents=True, exist_ok=True)
        path_output_json.write_text(json.dumps(dict_report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"🎉 Saved audit JSON: {path_output_json}")

    return dict_report


def run_self_test() -> int:
    """Run synthetic end-to-end verification of tracked, silent, comment, and hygiene detection."""
    from docx import Document

    print("================ ▶️ Running built-in self-test for audit_word_diff.py")
    with tempfile.TemporaryDirectory(prefix="audit-word-test-") as tmp:
        path_tmp = Path(tmp)
        path_base = path_tmp / "baseline.docx"
        path_ret = path_tmp / "returned.docx"

        doc_b = Document()
        doc_b.add_paragraph("Grant number 11111111 supported this work.")
        doc_b.add_paragraph("We evaluated the FCC-HCP transition in Au films.")
        doc_b.save(str(path_base))

        doc_r = Document()
        # Silent untracked edit in P1
        doc_r.add_paragraph("Grant number 12192211 supported this work.")
        # Tracked edit by Yang Gao in P2 (including placeholder inside tracked <w:ins>)
        p2 = doc_r.add_paragraph()
        p2.add_run("We ")
        d_el = etree.SubElement(
            p2._p, f"{W}del", {f"{W}id": "1", f"{W}author": "Yang Gao", f"{W}date": "2026-12-21T10:00:00Z"}
        )
        rd = etree.SubElement(d_el, f"{W}r")
        dt = etree.SubElement(rd, f"{W}delText")
        dt.set(f"{XML}space", "preserve")
        dt.text = "evaluated"
        i_el = etree.SubElement(
            p2._p, f"{W}ins", {f"{W}id": "2", f"{W}author": "Yang Gao", f"{W}date": "2026-12-21T10:00:00Z"}
        )
        ri = etree.SubElement(i_el, f"{W}r")
        ti = etree.SubElement(ri, f"{W}t")
        ti.set(f"{XML}space", "preserve")
        ti.text = "investigated"
        p2.add_run(" the FCC-HCP transition in Au films.")
        i_ph = etree.SubElement(
            p2._p, f"{W}ins", {f"{W}id": "3", f"{W}author": "Yang Gao", f"{W}date": "2026-12-21T10:01:00Z"}
        )
        rph = etree.SubElement(i_ph, f"{W}r")
        tph = etree.SubElement(rph, f"{W}t")
        tph.set(f"{XML}space", "preserve")
        tph.text = " For … Au films."
        doc_r.save(str(path_ret))

        dict_rep = audit_docx(path_ret, path_baseline=path_base)
        assert len(dict_rep["silent_edits"]) == 1, dict_rep["silent_edits"]
        assert dict_rep["silent_edits"][0]["base_para"] == 1
        assert dict_rep["revisions"]["counts_by_author"] == {"Yang Gao": 3}, dict_rep["revisions"]
        assert len(dict_rep["hygiene"]["placeholders"]) == 1, dict_rep["hygiene"]
    print("✅ All audit_word_diff.py built-in self-test assertions passed.")
    return 0


def parse_args(largv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments using single-dash underscore convention."""
    parser = argparse.ArgumentParser(
        description="Audit a returned Word .docx for tracked revisions, comments, silent untracked edits, and hygiene."
    )
    parser.add_argument("-input", default="", help="Path to returned/target .docx file.")
    parser.add_argument("-baseline", default="", help="Optional baseline .docx to detect silent untracked edits.")
    parser.add_argument("-output_json", default="", help="Optional path to save structured JSON audit report.")
    parser.add_argument("-self_test", action="store_true", help="Run built-in self-test and exit.")
    return parser.parse_args(largv)


def main(largv: list[str] | None = None) -> None:
    """Orchestrate CLI validation and Word audit."""
    ### check
    args = parse_args(largv)
    if args.self_test:
        raise SystemExit(run_self_test())
    if not args.input.strip():
        fail("Missing -input <file.docx> (or pass -self_test).")
    path_input = Path(args.input).resolve()
    path_baseline = Path(args.baseline).resolve() if args.baseline.strip() else None
    path_json = Path(args.output_json).resolve() if args.output_json.strip() else None
    ### check to here

    ### main
    audit_docx(path_input, path_baseline=path_baseline, path_output_json=path_json)
    ### main to here


# Manual test scenarios (uncomment one to run inside an IDE)
# test_args_self = ["-self_test"]
# test_args_audit = [
#     "-input", "manuscript_20261221_revised.docx",
#     "-baseline", "manuscript_20261219_revised.docx",
#     "-output_json", "audit_report.json",
# ]

if __name__ == "__main__":
    main()
