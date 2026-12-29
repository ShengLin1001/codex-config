#!/usr/bin/env python3
"""Deterministic academic prose rhythm & hard-rule QA linter for p-article-polishing & p-response-letter.

Zero external dependencies (Python 3.9+ stdlib only). Safely masks LaTeX math ($...$/$$...$$),
DOI URLs, HTML color tags, verbatim literature quotes, and scientific abbreviations (Fig., Eq.,
et al., etc.), skips reviewer quotes (#2F5496), headings, tables, code blocks, pure CJK lines,
and References sections, and enforces:
  1. Sentence-length rhythm (Mean, Median, P90, Max, SD burstiness) + WARN / HARD lists
  2. Dense trailing-clause chains, low-burstiness streaks, bare leading 'This/It + verb' [WARN],
     and RL 'Fig. R#' numbering continuity [WARN]
  3. LLM banned words (synced with language.md) + optional -extra_banned <path> + punctuation rules
     + SI stacked ref ('Section SX and Fig. SY') + manuscript trailing bare '(Section SX).'
  4. Binary line-ending consistency (mixed CRLF/LF fail + optional -require_crlf)
  5. Obsidian HTML/LaTeX safety (no raw $ or * inside colored <span>, balanced tags, zero ==/%%,
     valid local image paths, optional -forbid_lowercase_delta)
  6. Fast candidate-sentence check from stdin (-stdin) before presenting prose options to user

Functions:
    fail                  -- Unified error exit helper
    warn                  -- Unified warning output helper
    is_mostly_cjk         -- Detect pure Chinese/CJK lines to skip English sentence stats safely
    load_extra_banned     -- Load project-specific banned terms/regexes from a text file
    check_line_endings    -- Binary CRLF/LF consistency check
    mask_academic_text    -- Mask math, URLs, verbatim quotes, HTML tags, and abbreviations
    split_sentences       -- Split masked English prose into sentences without breaking units/abbrevs
    count_words           -- Count pure prose words excluding citation URLs and quotes
    check_structural_html -- Validate balanced <span>, Obsidian $/markdown safety, ==/%%, image links
    check_prose_text      -- Run full QA audit on text + optional binary bytes/base directory
    check_prose_document  -- Run full QA audit on one Markdown file
    run_self_test         -- Execute built-in unit assertions covering all rules & edge cases
    build_parser          -- Construct CLI parser (single-dash underscore flags)
"""

from __future__ import annotations

import argparse
import math
import re
import statistics
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

DOT_MASK = "\uE000"
COLOR_SENTINEL = "\uE001"
RE_H4_CAPTION = re.compile(r"^#{4,6}\s+(?=\*\*(?:<span[^>]*>)?(?:Fig\.|Figs\.|Table\s+|Scheme\s+))")
RE_LONG_PAREN = re.compile(r"\(([^()]{20,})\)")
RE_REPEAT_FULL_TERMS = [
    ("high-resolution transmission electron microscopy", re.compile(r"\bhigh-resolution transmission electron microscopy\b", re.IGNORECASE)),
    ("fast Fourier transform", re.compile(r"\bfast Fourier transform\b", re.IGNORECASE)),
]

RE_ABBR = re.compile(
    r"\b(?:Fig|Figs|Eq|Eqs|Ref|Refs|Sec|Secs|Tab|Tabs|Suppl|No|Nos|Vol|approx|ca|vs|e\.g|i\.e|Dr|Prof|Rev|Exp|Sim)\.",
    re.UNICODE,
)

# Universal LLM-tone & colloquial banned words synced with p-article-polishing/references/language.md & p-response-letter
LLLM_BANNED_PATTERNS = [
    r"\bdelve[ds]?\b",
    r"\bunderscore[ds]?\b",
    r"\bshowcase[ds]?\b",
    r"\bleverage[ds]?\b",
    r"\bharness(?:es|ed|ing)?\b",
    r"\bfoster(?:s|ed|ing)?\b",
    r"\bbolster(?:s|ed|ing)?\b",
    r"\bcatalyze[ds]?\b",
    r"\bunearth(?:s|ed|ing)?\b",
    r"\billuminate[ds]?\b",
    r"\bnavigate[ds]?\b",
    r"\bscrutinize[ds]?\b",
    r"\btranscend(?:s|ed|ing)?\b",
    r"\bboast(?:s|ed|ing)?\b",
    r"\bembark(?:s|ed|ing)?\b",
    r"\bgrapple[ds]?\b",
    r"\bjuxtapose[ds]?\b",
    r"\bencompass(?:es|ed|ing)?\b",
    r"\bemphasiz(?:e[ds]?|ing)\b",
    r"\bintricate(?:ly)?\b",
    r"\binnovative\b",
    r"\baccurately\b",
    r"\bgroundbreaking\b",
    r"\btransformative\b",
    r"\bmeticulous(?:ly)?\b",
    r"\bpivotal\b",
    r"\bnuanced\b",
    r"\bmultifaceted\b",
    r"\binvaluable\b",
    r"\bcommendable\b",
    r"\brenowned\b",
    r"\bexhaustive(?:ly)?\b",
    r"\bactionable\b",
    r"\badditionally\b",
    r"\bnotably\b",
    r"\bseamlessly\b",
    r"\bprofoundly\b",
    r"\bstrategically\b",
    r"\bthoughtfully\b",
    r"\bundoubtedly\b",
    r"\b(?:realm|tapestry|testament|journey|milestone|ecosystem|prowess|essence|intricacy|utilization)\b",
    r"\bshed light on\b",
    r"\bdeep dive\b",
    r"\bgame changer\b",
    r"\bvital role\b",
    r"\bknowledge gap\b",
    r"\beven so\b",
    r"(?:^|[.!?]\s+)still,",
    r"\bdip(?:s|ped|ping)?\b",
]

# Stacked SI reference patterns (prefer single target: either Section SX or Fig. SY)
RE_SI_STACKED_REF = re.compile(
    r"\b(?:Sections?\s+S\d+(?:\.\d+)?\s+and\s+Figs?\.\s+S\d+|Figs?\.\s+S\d+\s+and\s+Sections?\s+S\d+(?:\.\d+)?)\b"
)

# Manuscript mode: forbid trailing bare parenthetical SI section reference e.g. '... (Section S2).'
RE_MS_BARE_PAREN_SECTION = re.compile(r"\(\s*Sections?\s+S\d+(?:\.\d+)?\s*\)\s*[.!?]")

# Bare leading 'This/It + verb' warning (encourages explicit physical subject)
RE_BARE_THIS_IT = re.compile(
    r"^(?:This|It)\s+(?:is|was|are|were|has|have|had|does|do|did|can|may|might|will|would|could|should|"
    r"shows?|indicates?|suggests?|confirms?|demonstrates?|means?|implies?|explains?|reflects?|leads?|"
    r"results?|causes?|reduces?|increases?|lowers?|alters?|remains?|corresponds?|agrees?|provides?|"
    r"reveals?|highlights?|prevents?|enables?|makes?|allows?|gives?|yields?|occurs?|arises?|stems?|"
    r"depends?|requires?)\b"
)

# Mode-specific defaults matching academic prose benchmarks
DICT_MODE_DEFAULTS = {
    "rl": {
        "warn_words": 35,
        "hard_words": 45,
        "streak_words": 28,
        "target_desc": "mean 16-22w, p90 <= 32w, hard <= 45w",
    },
    "manuscript": {
        "warn_words": 35,
        "hard_words": 48,
        "streak_words": 30,
        "target_desc": "mean 18-25w, p90 <= 35w, hard <= 48w",
    },
}

LRL_ONLY_PATTERNS = [
    r"\bsee Response to Reviewer\b",
    r"\bwe respectfully disagree\b",
]

LCOLOR_MARKERS = ("#D93025", "#0B8043", "color:blue", "color:red", "color:#")


def fail(msg: str) -> None:
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def warn(msg: str) -> None:
    print(f"⚠️  {msg}")


def is_mostly_cjk(line: str) -> bool:
    """Return True when a line is Chinese/CJK prose (skip English word-count stats safely)."""
    n_cjk = len(re.findall(r"[\u4e00-\u9fff]", line))
    return n_cjk >= 8


def load_extra_banned(path_extra: Path | None) -> list[str]:
    """Load extra project-specific banned terms (plain word/phrase or 're:<pattern>') from file."""
    if path_extra is None:
        return []
    if not path_extra.is_file():
        fail(f"Extra banned list not found: {path_extra}")
    lpat: list[str] = []
    for raw_ln in path_extra.read_text(encoding="utf-8").splitlines():
        s = raw_ln.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("re:"):
            lpat.append(s[3:].strip())
        else:
            lpat.append(r"\b" + re.escape(s) + r"\b")
    return lpat


def check_line_endings(raw_bytes: bytes, require_crlf: bool = False) -> list[str]:
    """Detect mixed CRLF/LF line endings (always fail) and enforce pure CRLF when -require_crlf is set."""
    n_crlf = raw_bytes.count(b"\r\n")
    n_lf_only = raw_bytes.replace(b"\r\n", b"").count(b"\n")
    lerr: list[str] = []
    if n_crlf > 0 and n_lf_only > 0:
        lerr.append(f"Mixed line endings detected: {n_crlf} CRLF vs {n_lf_only} LF-only lines")
    elif require_crlf and n_lf_only > 0:
        lerr.append(f"Expected CRLF line endings (-require_crlf), found {n_lf_only} LF-only lines")
    return lerr


def mask_academic_text(line: str) -> str:
    """Mask math, URLs, verbatim quotes, HTML color tags, and scientific abbreviations."""
    s = line
    s = re.sub(r"“<i>.*?</i>”\s*\(https?://[^)]+\)", " __QUOTE__ ", s)
    s = re.sub(r"https?://[^\s)]+", "__URL__", s)
    s = re.sub(r"\$\$.*?\$\$", " __MATH__ ", s)
    s = re.sub(r"\$[^$]+\$", " __MATH__ ", s)
    s = re.sub(r"</?(?:span|u|i|b|em|strong|sup|sub|br)[^>]*>", "", s)
    s = s.replace("**", "").replace("*", "")
    s = re.sub(r"^\s*Response:\s*", "", s)
    s = re.sub(r"^\s*Reviewer\s*#\d+,\s*Comment\s*#\d+:\s*", "", s)
    s = re.sub(r"^\s*\(\d+\)\s+[A-Za-z][A-Za-z\s-]{1,25}\.\s+", "", s)
    s = re.sub(r"(\d)\.(\d)", rf"\1{DOT_MASK}\2", s)
    s = RE_ABBR.sub(lambda m: m.group(0).replace(".", DOT_MASK), s)
    s = re.sub(r"\bet al\.(?=\s*(?:[,;(]|\d|[a-z]))", f"et al{DOT_MASK}", s)
    s = re.sub(r"(?<!\d )(?<!\d)\b([A-Z])\.(?=\s+[A-Z])", rf"\1{DOT_MASK}", s)
    return s


def split_sentences(masked: str) -> list[str]:
    """Split masked academic prose into individual sentences."""
    lpart = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(“\"_])", masked.strip())
    return [part.replace(DOT_MASK, ".").strip() for part in lpart if part.strip()]


def count_words(sent: str) -> int:
    """Count pure prose words, excluding pure DOI citation parentheses and verbatim quote placeholders."""
    clean = re.sub(r"\((?:__URL__[,;\s]*)+\)", "", sent)
    clean = clean.replace("__QUOTE__", "")
    ltok = re.findall(r"[A-Za-z0-9_]+(?:[-'][A-Za-z0-9_]+)*", clean)
    return len(ltok)


def check_structural_html(
    path_base_dir: Path | None,
    raw: str,
    lline: list[str],
    mode: str,
    forbid_lowercase_delta: bool = False,
) -> list[str]:
    """Check tag balance, Obsidian $/markdown safety inside colored spans, leftover ==/%%, and image links."""
    lerr: list[str] = []
    if len(re.findall(r"<span\b", raw)) != len(re.findall(r"</span>", raw)):
        lerr.append("Document-wide unbalanced <span> tags")

    in_code_block = False
    in_refs = False
    for idx, ln in enumerate(lline, 1):
        s_strip = ln.strip()
        if s_strip.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        if re.match(r"^#{1,3}\s+References\b", s_strip, re.IGNORECASE):
            in_refs = True

        if "==" in ln or "%%" in ln:
            lerr.append(f"L{idx}: leftover inline annotation marker (== or %%)")
        if forbid_lowercase_delta and re.search(r"\\delta\b", ln):
            lerr.append(f"L{idx}: lowercase \\delta found (-forbid_lowercase_delta; prefer \\Delta)")

        is_rev_line = "#2F5496" in ln or s_strip.endswith("</i></span>")
        if not is_rev_line:
            n_open = len(re.findall(r"<span\b", ln))
            n_close = len(re.findall(r"</span>", ln))
            if n_open != n_close:
                lerr.append(f"L{idx}: unbalanced <span> ({n_open} open vs {n_close} close)")

        for m in re.finditer(r'<span style="color:([^"]+)">(.*?)</span>', ln):
            color_val = m.group(1).strip()
            inner = m.group(2)
            if color_val.upper() == "#2F5496":
                continue
            if mode == "manuscript" and color_val.lower() == "blue":
                continue
            if "$" in inner:
                lerr.append(f"L{idx}: raw $ inside colored <span> ({color_val}): {inner[:60]}")
            if "*" in inner:
                lerr.append(f"L{idx}: raw * inside colored <span> ({color_val}): {inner[:60]}")

        if path_base_dir is not None:
            for m in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", ln):
                target = m.group(1).strip()
                if target.startswith(("http://", "https://")):
                    continue
                path_img = (path_base_dir / target).resolve()
                if not path_img.is_file():
                    lerr.append(f"L{idx}: broken image link -> {path_img}")

        if mode == "rl" and not is_rev_line and not in_refs:
            if re.search(r"\bRefs?\.\s*\[", ln):
                lerr.append(f"L{idx}: bare Ref. [X] in RL prose (use https://doi.org/...): {s_strip[:90]}")

    return lerr


def check_prose_text(
    raw: str,
    mode: str,
    scope: str,
    warn_words: int,
    hard_words: int,
    strict_punct: bool = True,
    forbid_lowercase_delta: bool = False,
    lextra_banned: list[str] | None = None,
    path_base_dir: Path | None = None,
    raw_bytes: bytes | None = None,
    require_crlf: bool = False,
) -> dict:
    """Run full prose rhythm and hard-rule audit on raw Markdown text."""
    lline = raw.splitlines()
    dict_cfg = DICT_MODE_DEFAULTS[mode]
    streak_words = dict_cfg["streak_words"]

    lstruct_err: list[str] = []
    if raw_bytes is not None:
        lstruct_err.extend(check_line_endings(raw_bytes, require_crlf=require_crlf))
    lstruct_err.extend(
        check_structural_html(
            path_base_dir=path_base_dir,
            raw=raw,
            lline=lline,
            mode=mode,
            forbid_lowercase_delta=forbid_lowercase_delta,
        )
    )

    lsent: list[tuple[int, int, str]] = []
    lwarn_len: list[str] = []
    lfail_len: list[str] = []
    ldense: list[str] = []
    lbanned: list[str] = []
    lbare_this: list[str] = []
    lsoft_warn: list[str] = []
    lfig_r_nums: set[int] = set()
    dict_full_term_hits: dict[str, list[int]] = {name: [] for name, _ in RE_REPEAT_FULL_TERMS}

    in_code_block = False
    in_frontmatter = False
    in_refs = False
    in_display_math = False

    lactive_banned = (
        list(LLLM_BANNED_PATTERNS)
        + (LRL_ONLY_PATTERNS if mode == "rl" else [])
        + (list(lextra_banned) if lextra_banned else [])
    )

    for idx, ln in enumerate(lline, 1):
        s_strip = ln.strip()
        if idx == 1 and s_strip == "---":
            in_frontmatter = True
            continue
        if in_frontmatter:
            if s_strip == "---":
                in_frontmatter = False
            continue
        if s_strip.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        if s_strip.startswith("$$"):
            if s_strip == "$$" or not s_strip.endswith("$$") or len(s_strip) == 2:
                in_display_math = not in_display_math
            continue
        if in_display_math:
            continue
        if re.match(r"^#{1,3}\s+References\b", s_strip, re.IGNORECASE):
            in_refs = True
            continue
        if in_refs:
            continue

        is_h4_caption = bool(RE_H4_CAPTION.match(s_strip))
        if is_h4_caption:
            s_strip = RE_H4_CAPTION.sub("", s_strip)

        if (
            not s_strip
            or s_strip.startswith("#")
            or s_strip.startswith("---")
            or s_strip.startswith("![")
            or s_strip.startswith("|")
            or s_strip.startswith(">")
        ):
            continue
        if "#2F5496" in s_strip or s_strip.endswith("</i></span>"):
            continue
        if mode == "rl":
            for m_fr in re.finditer(r"\bFigs?\.\s*R(\d+)\b", s_strip):
                lfig_r_nums.add(int(m_fr.group(1)))
        if scope == "colored" and not any(tok in s_strip for tok in LCOLOR_MARKERS):
            continue
        if is_mostly_cjk(s_strip):
            continue

        is_bold_caption = (not is_h4_caption) and bool(
            re.match(r"^\*\*(?:<span[^>]*>)?(?:Fig\.|Table\s+\d|Scheme\s+\d)", s_strip)
        )

        # In -scope colored, preserve full sentences spanning inline $\color{...}$ / <span> boundaries
        # instead of slicing each <span> into short fragments that falsely pass sentence-length checks.
        if scope == "colored":
            def _mark_colored_span(m_sp: re.Match) -> str:
                if m_sp.group(1).strip().upper() == "#2F5496":
                    return ""
                return COLOR_SENTINEL + m_sp.group(2)

            s_marked = re.sub(r'<span style="color:([^"]+)">(.*?)</span>', _mark_colored_span, s_strip)
            s_marked = re.sub(r"\$\\(?:textcolor|color)\{[^}]+\}\{(.*?)\}\$", COLOR_SENTINEL + r"$\1$", s_marked)
            if COLOR_SENTINEL not in s_marked:
                continue
            lchunks = [s_marked]
        else:
            lchunks = [s_strip]

        for chunk in lchunks:
            chunk_clean = chunk.replace(COLOR_SENTINEL, "")
            no_quote = re.sub(r"“<i>.*?</i>”\s*\(https?://[^)]+\)", "", chunk_clean)
            no_q_url = re.sub(r"https?://\S+", "", no_quote)
            no_entity = re.sub(r"&[A-Za-z0-9#]+;", "", no_q_url)
            plain_no_tags = re.sub(r"</?(?:span|u|i|b|em|strong|sup|sub|br)[^>]*>", "", no_entity)

            if scope == "colored":
                # Only audit banned/punct/length on full sentences that touch at least one colored span
                masked_marked = mask_academic_text(chunk)
                ltarget_sents = [s for s in split_sentences(masked_marked) if COLOR_SENTINEL in s]
                # Re-derive clean sentence text for banned/punct/soft-warn checks
                lplain_sents = [
                    re.sub(r"</?(?:span|u|i|b|em|strong|sup|sub|br)[^>]*>", "", s.replace(COLOR_SENTINEL, ""))
                    for s in ltarget_sents
                ]
            else:
                lplain_sents = [plain_no_tags]
                ltarget_sents = split_sentences(mask_academic_text(chunk_clean))

            for seg in lplain_sents:
                for pat in lactive_banned:
                    for m_b in re.finditer(pat, seg, re.IGNORECASE):
                        lbanned.append(f"L{idx}: banned '{m_b.group(0)}' -> {seg[:95]}")

                if RE_SI_STACKED_REF.search(seg):
                    lbanned.append(f"L{idx}: stacked SI ref (Section SX and Fig. SY) -> {seg[:95]}")
                if mode == "manuscript" and RE_MS_BARE_PAREN_SECTION.search(seg):
                    lbanned.append(f"L{idx}: bare trailing (Section SX). in manuscript -> {seg[:95]}")

                if strict_punct:
                    if ";" in seg:
                        lbanned.append(f"L{idx}: semicolon in prose -> {seg[:95]}")
                    if "—" in seg:
                        lbanned.append(f"L{idx}: em-dash in prose -> {seg[:95]}")

                for term_name, term_re in RE_REPEAT_FULL_TERMS:
                    if term_re.search(seg):
                        dict_full_term_hits[term_name].append(idx)

                for m_p in RE_LONG_PAREN.finditer(seg):
                    inner_p = m_p.group(1)
                    if re.search(r"https?://|doi\.org|\b(?:Figs?|Tables?|Sections?|Pages?|Lines?|Refs?)\b", inner_p, re.IGNORECASE):
                        continue
                    pw = count_words(inner_p)
                    if pw >= 8:
                        lsoft_warn.append(f"L{idx}: long parenthetical ({pw}w) -> ({inner_p[:70]})")

            if is_bold_caption:
                continue

            for sent_raw in ltarget_sents:
                sent = sent_raw.replace(COLOR_SENTINEL, "")
                w = count_words(sent)
                if w < 3:
                    continue
                lsent.append((idx, w, sent))
                lword = sent.split()
                preview = " ".join(lword[:8]) + " ... " + " ".join(lword[-5:]) if len(lword) > 14 else sent
                if w > hard_words:
                    lfail_len.append(f"L{idx} [{w}w] [FAIL] {preview}")
                elif w > warn_words:
                    lwarn_len.append(f"L{idx} [{w}w] [INFO >{warn_words}w] {preview}")

                if RE_BARE_THIS_IT.match(sent):
                    lbare_this.append(f"L{idx}: bare leading pronoun -> {preview}")

                sent_no_loc = re.sub(r"\(Pages?\s+[^)]+\)", "", sent)
                sent_no_numlist = re.sub(r"(?:__MATH__|\d+(?:\.\d+)?)\s*,\s*", "", sent_no_loc)
                n_comma = sent_no_numlist.count(",")
                n_trail = len(
                    re.findall(
                        r",\s*(?:which|whereas|wherein|thereby|showing|indicating|highlighting|demonstrating|confirming|suggesting|revealing|yielding)\b",
                        sent_no_loc,
                        re.IGNORECASE,
                    )
                )
                if n_trail >= 2 or (n_comma >= 5 and w > 30):
                    ldense.append(f"L{idx} [{w}w, commas={n_comma}, trail={n_trail}] {preview}")

    lwc = [w for _, w, _ in lsent]
    n_s = len(lwc)
    mean_w = statistics.mean(lwc) if n_s else 0.0
    med_w = statistics.median(lwc) if n_s else 0.0
    sd_w = statistics.stdev(lwc) if n_s > 1 else 0.0
    lwc_sorted = sorted(lwc)
    p90_w = lwc_sorted[min(n_s - 1, int(math.ceil(0.90 * n_s)) - 1)] if n_s else 0
    max_w = max(lwc) if n_s else 0

    streak = 0
    lstreak: list[str] = []
    for idx, w, _ in lsent:
        if w > streak_words:
            streak += 1
            if streak == 4:
                lstreak.append(f"L{idx}: 4+ consecutive sentences > {streak_words}w")
        else:
            streak = 0

    lfig_r_warn: list[str] = []
    if mode == "rl" and lfig_r_nums:
        max_r = max(lfig_r_nums)
        lmissing = [n for n in range(1, max_r + 1) if n not in lfig_r_nums]
        if lmissing:
            lfig_r_warn.append(
                f"Non-contiguous Fig. R# numbering: found {sorted(lfig_r_nums)}, missing {[f'R{n}' for n in lmissing]}"
            )

    for term_name, lhit_lines in dict_full_term_hits.items():
        if len(lhit_lines) > 1:
            lsoft_warn.append(
                f"Repeated full spelling of '{term_name}' ({len(lhit_lines)}x at L{', L'.join(str(x) for x in lhit_lines[:5])}); use acronym after first mention"
            )

    return {
        "n_sent": n_s,
        "mean_w": mean_w,
        "med_w": med_w,
        "p90_w": p90_w,
        "max_w": max_w,
        "sd_w": sd_w,
        "lstruct_err": lstruct_err,
        "lbanned": lbanned,
        "lfail_len": lfail_len,
        "lwarn_len": lwarn_len,
        "ldense": ldense,
        "lstreak": lstreak,
        "lbare_this": lbare_this,
        "lsoft_warn": lsoft_warn,
        "lfig_r_warn": lfig_r_warn,
    }


def check_prose_document(
    path_md: Path,
    mode: str,
    scope: str,
    warn_words: int,
    hard_words: int,
    strict_punct: bool = True,
    forbid_lowercase_delta: bool = False,
    lextra_banned: list[str] | None = None,
    require_crlf: bool = False,
) -> dict:
    """Run full prose rhythm and hard-rule audit on a Markdown file."""
    raw_bytes = path_md.read_bytes()
    raw = raw_bytes.decode("utf-8")
    return check_prose_text(
        raw=raw,
        mode=mode,
        scope=scope,
        warn_words=warn_words,
        hard_words=hard_words,
        strict_punct=strict_punct,
        forbid_lowercase_delta=forbid_lowercase_delta,
        lextra_banned=lextra_banned,
        path_base_dir=path_md.parent,
        raw_bytes=raw_bytes,
        require_crlf=require_crlf,
    )


def run_self_test() -> int:
    """Verify tokenizer, new banned words, optional \\delta, CRLF, stacked SI ref, bare This, Fig. R# & stdin."""
    print("================ ▶️ Running built-in self-test for check_academic_prose.py")
    # 1. Unit period & initials
    s_masked = mask_academic_text(
        "As shown in Fig. 1(a), J. Pei et al. found 0.6 meV/atom up to 1000 K. Next, we compare Cu and Ag."
    )
    ls = split_sentences(s_masked)
    assert len(ls) == 2 and ls[1].startswith("Next,"), ls

    # 2. URL trailing paren/period
    s_url = mask_academic_text("See our prior work (https://doi.org/10.1016/j.actamat.2026.122000). Next sentence here.")
    assert len(split_sentences(s_url)) == 2

    # 3. Verbatim AM 2026 quote masking
    s_q = mask_academic_text(
        'Short intro. “<i>This verbatim quote delves intricately into pivotal nuances; however — long text.</i>” (https://doi.org/10.1000/xyz) Next short sentence.'
    )
    assert len(split_sentences(s_q)) == 2

    # 4. Lowercase \delta allowed by default, blocked only with -forbid_lowercase_delta
    res_delta_ok = check_prose_text(r"The Kronecker symbol $\delta_{ij}$ is standard.", "manuscript", "all", 35, 48)
    assert not res_delta_ok["lstruct_err"], res_delta_ok
    res_delta_fail = check_prose_text(
        r"The difference $\delta E$ is small.", "manuscript", "all", 35, 48, forbid_lowercase_delta=True
    )
    assert len(res_delta_fail["lstruct_err"]) == 1, res_delta_fail

    # 5. Newly synced 7 banned words + Even so/Still/dip + SI stacked ref + bare (Section S2).
    res_new = check_prose_text(
        "We emphasize this intricate, innovative journey to accurately assess utilization and essence. "
        "Even so, the curve shows a dip. Still, details appear in Section S2 and Fig. S3. "
        "More data are given (Section S4). This shows a clear trend.",
        mode="manuscript",
        scope="all",
        warn_words=35,
        hard_words=48,
    )
    assert len(res_new["lbanned"]) >= 12, res_new["lbanned"]
    assert len(res_new["lbare_this"]) == 1, res_new["lbare_this"]

    # 6. Fig. R# continuity warning + extra_banned + mixed CRLF/LF detection
    with tempfile.TemporaryDirectory(prefix="prose-qa-") as tmp:
        path_extra = Path(tmp) / "extra.txt"
        path_extra.write_text("# project banned\nprimarily sets\nre:\\bmaps?\\b\n", encoding="utf-8")
        lextra = load_extra_banned(path_extra)

        p_mix = Path(tmp) / "mixed.md"
        p_mix.write_bytes(b"As shown in Fig. R1, strain primarily sets the threshold.\r\nAs shown in Fig. R3, strain maps vary.\n")
        res_mix = check_prose_document(p_mix, "rl", "all", 35, 45, lextra_banned=lextra)
        assert any("Mixed line endings" in e for e in res_mix["lstruct_err"]), res_mix["lstruct_err"]
        assert len(res_mix["lbanned"]) == 2, res_mix["lbanned"]
        assert len(res_mix["lfig_r_warn"]) == 1 and "R2" in res_mix["lfig_r_warn"][0], res_mix["lfig_r_warn"]

        p_ok = Path(tmp) / "ok.md"
        p_ok.write_bytes(
            b'<span style="color:#2F5496"><i>Reviewer mentions loading; delve - Ref. [1].</i></span>\r\n\r\n'
            b'**Response:** <span style="color:#D93025">We agree with your observation.</span> '
            b'As shown in Fig. R1, the barrier drops from $55.0$ to $16.6\\text{ meV/atom}$.\r\n'
        )
        res_ok = check_prose_document(p_ok, "rl", "all", 35, 45, require_crlf=True)
        assert not res_ok["lstruct_err"] and not res_ok["lbanned"] and not res_ok["lfail_len"] and not res_ok["lfig_r_warn"], res_ok

    # 7. -scope colored preserves full sentences split by inline $\color{...}$ + #### Fig. S* caption audit + soft warnings
    colored_split = (
        '<span style="color:#D93025">The calculated stacking fault energy varies monotonically across the full uniaxial tension and compression regime as a function of</span> '
        r'$\color{#D93025}{a_{\parallel}}$ '
        '<span style="color:#D93025">while the interatomic layer spacing simultaneously relaxes along the out of plane direction for gold copper silver and aluminum films under every simulated strain state without any sudden discontinuity.</span>'
    )
    res_col = check_prose_text(colored_split, "manuscript", "colored", 35, 48)
    assert len(res_col["lfail_len"]) == 1, res_col

    h4_cap = "#### **Fig. S1.** We delve into the high-resolution transmission electron microscopy and fast Fourier transform images (which were acquired under standard laboratory conditions without applying any extra post processing filters).\nThe second high-resolution transmission electron microscopy check uses fast Fourier transform."
    res_h4 = check_prose_text(h4_cap, "manuscript", "all", 35, 48)
    assert any("delve" in b for b in res_h4["lbanned"]), res_h4["lbanned"]
    assert any("long parenthetical" in w for w in res_h4["lsoft_warn"]), res_h4["lsoft_warn"]
    assert sum("Repeated full spelling" in w for w in res_h4["lsoft_warn"]) == 2, res_h4["lsoft_warn"]

    print("✅ All 7 built-in self-test assertion groups passed.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deterministic academic prose rhythm & hard-rule QA linter (zero external deps)."
    )
    parser.add_argument("path", nargs="?", default=None, help="Target Markdown file to audit (omit when using -stdin or -self_test)")
    parser.add_argument(
        "-mode",
        choices=list(DICT_MODE_DEFAULTS.keys()),
        default="rl",
        help="Document preset: rl (hard=45w, DOI & Fig. R# check) or manuscript (hard=48w)",
    )
    parser.add_argument(
        "-scope",
        choices=["all", "colored"],
        default="all",
        help="Audit all lines (all) or only colored revision lines (colored)",
    )
    parser.add_argument("-warn_words", type=int, default=0, help="Override warning sentence length threshold (default 35)")
    parser.add_argument("-hard_words", type=int, default=0, help="Override hard fail sentence length threshold (rl=45, manuscript=48)")
    parser.add_argument("-no_strict_punct", action="store_true", help="Do not fail on semicolons or em-dashes")
    parser.add_argument("-forbid_lowercase_delta", action="store_true", help="Fail on lowercase \\delta (opt-in for projects enforcing \\Delta)")
    parser.add_argument("-require_crlf", action="store_true", help="Fail if file contains LF-only lines instead of pure CRLF")
    parser.add_argument("-extra_banned", default="", help="Optional path to newline-delimited extra banned terms / re:<pattern>")
    parser.add_argument("-stdin", action="store_true", help="Read candidate prose snippet from stdin for quick pre-option check")
    parser.add_argument("-self_test", action="store_true", help="Run built-in unit self-test and exit")
    return parser


def main() -> int:
    ### ================ check ================
    args = build_parser().parse_args()
    if args.self_test:
        return run_self_test()
    if not args.stdin and not args.path:
        fail("Missing target Markdown path (or pass -stdin / -self_test).")
    dict_mode_cfg = DICT_MODE_DEFAULTS[args.mode]
    warn_w = args.warn_words if args.warn_words > 0 else dict_mode_cfg["warn_words"]
    hard_w = args.hard_words if args.hard_words > 0 else dict_mode_cfg["hard_words"]
    if warn_w >= hard_w:
        fail(f"Invalid thresholds: -warn_words ({warn_w}) must be < -hard_words ({hard_w})")
    lextra = load_extra_banned(Path(args.extra_banned).resolve()) if args.extra_banned.strip() else []
    ### to here

    ### ================ prepare & main ================
    if args.stdin:
        raw_in = sys.stdin.read()
        print(
            f"================ 🔍 Academic Prose & Hard-Rule QA: <stdin> "
            f"(mode={args.mode}, scope={args.scope}, target: {dict_mode_cfg['target_desc']})"
        )
        dict_res = check_prose_text(
            raw=raw_in,
            mode=args.mode,
            scope=args.scope,
            warn_words=warn_w,
            hard_words=hard_w,
            strict_punct=not args.no_strict_punct,
            forbid_lowercase_delta=args.forbid_lowercase_delta,
            lextra_banned=lextra,
        )
    else:
        path_target = Path(args.path).resolve()
        if not path_target.is_file():
            fail(f"Target file not found: {path_target}")
        print(
            f"================ 🔍 Academic Prose & Hard-Rule QA: {path_target.name} "
            f"(mode={args.mode}, scope={args.scope}, target: {dict_mode_cfg['target_desc']})"
        )
        dict_res = check_prose_document(
            path_md=path_target,
            mode=args.mode,
            scope=args.scope,
            warn_words=warn_w,
            hard_words=hard_w,
            strict_punct=not args.no_strict_punct,
            forbid_lowercase_delta=args.forbid_lowercase_delta,
            lextra_banned=lextra,
            require_crlf=args.require_crlf,
        )

    print(
        f"📊 prose-rhythm: {dict_res['n_sent']} sentences | mean={dict_res['mean_w']:.1f}w | "
        f"median={dict_res['med_w']:.1f}w | p90={dict_res['p90_w']}w | max={dict_res['max_w']}w | "
        f"sd={dict_res['sd_w']:.1f}w | >{warn_w}w={len(dict_res['lwarn_len'])} | >{hard_w}w={len(dict_res['lfail_len'])}"
    )
    print(
        f"📊 hard-checks : struct_errs={len(dict_res['lstruct_err'])} | banned/punct={len(dict_res['lbanned'])} | "
        f"dense_clause={len(dict_res['ldense'])} | low_burstiness={len(dict_res['lstreak'])} | "
        f"bare_this={len(dict_res['lbare_this'])} | soft_warn={len(dict_res['lsoft_warn'])} | "
        f"fig_r_warn={len(dict_res['lfig_r_warn'])}"
    )

    if dict_res["lstruct_err"]:
        print("\n❌ STRUCTURAL / RENDERING ERRORS:")
        for item in dict_res["lstruct_err"]:
            print("  -", item)
    if dict_res["lbanned"]:
        print("\n❌ BANNED WORD / PUNCTUATION HITS:")
        for item in dict_res["lbanned"]:
            print("  -", item)
    if dict_res["lfail_len"]:
        print(f"\n❌ OVER HARD LIMIT (>{hard_w}w):")
        for item in dict_res["lfail_len"]:
            print("  -", item)
    if dict_res["lwarn_len"]:
        print(f"\nℹ️  INFO (>{warn_w}w, non-failing rhythm telemetry up to {hard_w}w):")
        for item in dict_res["lwarn_len"]:
            print("  -", item)
    if dict_res["ldense"]:
        print("\n⚠️  DENSE CLAUSE CHAINS:")
        for item in dict_res["ldense"]:
            print("  -", item)
    if dict_res["lstreak"]:
        print("\n⚠️  LOW BURSTINESS STREAKS:")
        for item in dict_res["lstreak"]:
            print("  -", item)
    if dict_res["lbare_this"]:
        print("\n⚠️  BARE LEADING THIS/IT + VERB:")
        for item in dict_res["lbare_this"]:
            print("  -", item)
    if dict_res["lsoft_warn"]:
        print("\n⚠️  SOFT PROSE WARNINGS (long parentheticals / repeated acronyms):")
        for item in dict_res["lsoft_warn"]:
            print("  -", item)
    if dict_res["lfig_r_warn"]:
        print("\n⚠️  FIG. R# CONTINUITY:")
        for item in dict_res["lfig_r_warn"]:
            print("  -", item)

    has_fail = bool(dict_res["lstruct_err"] or dict_res["lbanned"] or dict_res["lfail_len"])
    if has_fail:
        print("❌ QA FAILED: fix structural, banned/punctuation, or hard sentence-length violations above.")
        return 1
    print("🎉 QA PASSED: zero structural, banned/punctuation, or hard-limit violations.")
    return 0
    ### to here


if __name__ == "__main__":
    raise SystemExit(main())
