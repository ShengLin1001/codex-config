#!/usr/bin/env python3
"""Deterministic academic prose rhythm & hard-rule QA linter for p-article-polishing & p-response-letter.

Zero external dependencies (Python 3.9+ stdlib only). Safely masks LaTeX math ($...$/$$...$$),
DOI URLs, HTML color tags, verbatim literature quotes, and scientific abbreviations (Fig., Eq.,
et al., etc.), skips reviewer quotes (#2F5496), headings, tables, code blocks, pure CJK lines,
and References sections, and enforces:
  1. Sentence-length rhythm (Mean, Median, P90, Max, SD burstiness) + WARN / HARD lists
  2. Dense trailing-clause chains and low-burstiness streaks (>=4 consecutive long sentences)
  3. LLM banned words + punctuation rules (semicolons, em-dashes, bare Ref. [X] in RL mode)
  4. Obsidian HTML/LaTeX safety (no raw $ or * inside colored <span>, balanced tags, zero ==/%%,
     valid local image paths)

Functions:
    fail                  -- Unified error exit helper
    warn                  -- Unified warning output helper
    is_mostly_cjk         -- Detect pure Chinese/CJK lines to skip English sentence stats safely
    mask_academic_text    -- Mask math, URLs, verbatim quotes, HTML tags, and abbreviations
    split_sentences       -- Split masked English prose into sentences without breaking units/abbrevs
    count_words           -- Count pure prose words excluding citation URLs and quotes
    check_structural_html -- Validate balanced <span>, Obsidian $/markdown safety, ==/%%, image links
    check_prose_document  -- Run full QA audit on one Markdown file and print structured summary
    run_self_test         -- Execute built-in unit assertions covering tokenizer & rendering edge cases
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

RE_ABBR = re.compile(
    r"\b(?:Fig|Figs|Eq|Eqs|Ref|Refs|Sec|Secs|Tab|Tabs|Suppl|No|Nos|Vol|approx|ca|vs|e\.g|i\.e|Dr|Prof|Rev|Exp|Sim)\.",
    re.UNICODE,
)

# Universal LLM-tone banned words from p-article-polishing/references/language.md & p-response-letter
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
    r"\b(?:realm|tapestry|testament|milestone|ecosystem|prowess|intricacy)\b",
    r"\bshed light on\b",
    r"\bdeep dive\b",
    r"\bgame changer\b",
    r"\bvital role\b",
    r"\bknowledge gap\b",
]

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


def mask_academic_text(line: str) -> str:
    """Mask math, URLs, verbatim quotes, HTML color tags, and scientific abbreviations."""
    s = line
    # Mask verbatim literature quotes in AM 2026 format so quoted authors' prose is not penalized
    s = re.sub(r"“<i>.*?</i>”\s*\(https?://[^)]+\)", " __QUOTE__ ", s)
    # Mask URLs without swallowing trailing closing parentheses or sentence periods
    s = re.sub(r"https?://[^\s)]+", "__URL__", s)
    # Mask LaTeX display/inline math as single tokens
    s = re.sub(r"\$\$.*?\$\$", " __MATH__ ", s)
    s = re.sub(r"\$[^$]+\$", " __MATH__ ", s)
    # Strip HTML formatting tags and markdown emphasis markers
    s = re.sub(r"</?(?:span|u|i|b|em|strong|sup|sub|br)[^>]*>", "", s)
    s = s.replace("**", "").replace("*", "")
    # Remove leading "**Response:**", "**Reviewer #X, Comment #Y:**", or "(1) Short heading." prefixes
    s = re.sub(r"^\s*Response:\s*", "", s)
    s = re.sub(r"^\s*Reviewer\s*#\d+,\s*Comment\s*#\d+:\s*", "", s)
    s = re.sub(r"^\s*\(\d+\)\s+[A-Za-z][A-Za-z\s-]{1,25}\.\s+", "", s)
    # Protect decimal numbers and section numbers (e.g. 3.1.2, 0.249)
    s = re.sub(r"(\d)\.(\d)", rf"\1{DOT_MASK}\2", s)
    # Protect scientific abbreviations (Fig., Eq., et al., etc.)
    s = RE_ABBR.sub(lambda m: m.group(0).replace(".", DOT_MASK), s)
    s = re.sub(r"\bet al\.(?=\s*(?:[,;(]|\d|[a-z]))", f"et al{DOT_MASK}", s)
    # Protect single-letter author initials (e.g. 'J. Pei') without masking units like '1000 K. Next'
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


def check_structural_html(path_md: Path, raw: str, lline: list[str], mode: str) -> list[str]:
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
        if re.search(r"\\delta\b", ln):
            lerr.append(f"L{idx}: lowercase \\delta found (prefer \\Delta for differences)")

        # Reviewer quotes (#2F5496) legitimately span <br>\n across two lines
        is_rev_line = "#2F5496" in ln or s_strip.endswith("</i></span>")
        if not is_rev_line:
            n_open = len(re.findall(r"<span\b", ln))
            n_close = len(re.findall(r"</span>", ln))
            if n_open != n_close:
                lerr.append(f"L{idx}: unbalanced <span> ({n_open} open vs {n_close} close)")

        # Obsidian CodeMirror 6 renders raw $ and markdown */** inside colored HTML <span> verbatim.
        # In manuscript mode, legacy <span style="color:blue"> blocks are parsed by md2word, so enforce
        # strict Obsidian rules on review colors (#D93025, #0B8043, red) and all colors in rl mode.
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

        # Verify local Markdown image links exist on disk
        for m in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", ln):
            target = m.group(1).strip()
            if target.startswith(("http://", "https://")):
                continue
            path_img = (path_md.parent / target).resolve()
            if not path_img.is_file():
                lerr.append(f"L{idx}: broken image link -> {path_img}")

        # RL-only: forbid bare Ref. [X] in author prose (AM 2026 DOI URL standard)
        if mode == "rl" and not is_rev_line and not in_refs:
            if re.search(r"\bRefs?\.\s*\[", ln):
                lerr.append(f"L{idx}: bare Ref. [X] in RL prose (use https://doi.org/...): {s_strip[:90]}")

    return lerr


def check_prose_document(
    path_md: Path,
    mode: str,
    scope: str,
    warn_words: int,
    hard_words: int,
    strict_punct: bool = True,
) -> dict:
    """Run full prose rhythm and hard-rule audit on a Markdown file."""
    raw = path_md.read_text(encoding="utf-8")
    lline = raw.splitlines()
    dict_cfg = DICT_MODE_DEFAULTS[mode]
    streak_words = dict_cfg["streak_words"]

    lstruct_err = check_structural_html(path_md, raw, lline, mode)

    lsent: list[tuple[int, int, str]] = []
    lwarn_len: list[str] = []
    lfail_len: list[str] = []
    ldense: list[str] = []
    lbanned: list[str] = []

    in_code_block = False
    in_frontmatter = False
    in_refs = False
    in_display_math = False

    lactive_banned = list(LLLM_BANNED_PATTERNS) + (LRL_ONLY_PATTERNS if mode == "rl" else [])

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

        if (
            not s_strip
            or s_strip.startswith("#")
            or s_strip.startswith("---")
            or s_strip.startswith("![")
            or s_strip.startswith("|")
            or s_strip.startswith(">")
        ):
            continue
        # Skip reviewer original comments (#2F5496 italic lines)
        if "#2F5496" in s_strip or s_strip.endswith("</i></span>"):
            continue
        # Scope filter: only audit colored revision lines when requested
        if scope == "colored" and not any(tok in s_strip for tok in LCOLOR_MARKERS):
            continue
        # Skip pure Chinese/CJK lines for English sentence & banned-word checks
        if is_mostly_cjk(s_strip):
            continue

        is_caption = bool(re.match(r"^\*\*(?:<span[^>]*>)?(?:Fig\.|Table\s+\d|Scheme\s+\d)", s_strip))

        # When scope == "colored", audit each colored span independently so non-adjacent spans never fuse
        if scope == "colored":
            lchunks = [
                m.group(2).strip()
                for m in re.finditer(r'<span style="color:([^"]+)">(.*?)</span>', s_strip)
                if m.group(1).strip().upper() != "#2F5496" and m.group(2).strip()
            ]
            if not lchunks:
                continue
        else:
            lchunks = [s_strip]

        for chunk in lchunks:
            # Remove verbatim literature quotes before checking our own banned words & punctuation
            no_quote = re.sub(r"“<i>.*?</i>”\s*\(https?://[^)]+\)", "", chunk)
            no_q_url = re.sub(r"https?://\S+", "", no_quote)
            # Strip HTML entities (e.g. &nbsp;) before checking semicolons
            no_entity = re.sub(r"&[A-Za-z0-9#]+;", "", no_q_url)

            for pat in lactive_banned:
                if re.search(pat, no_q_url, re.IGNORECASE):
                    lbanned.append(f"L{idx}: banned /{pat}/ -> {no_q_url[:95]}")

            if strict_punct:
                if ";" in no_entity:
                    lbanned.append(f"L{idx}: semicolon in prose -> {no_entity[:95]}")
                if "—" in no_entity:
                    lbanned.append(f"L{idx}: em-dash in prose -> {no_entity[:95]}")

            if is_caption:
                continue

            masked = mask_academic_text(chunk)
            for sent in split_sentences(masked):
                w = count_words(sent)
                if w < 3:
                    continue
                lsent.append((idx, w, sent))
                lword = sent.split()
                preview = " ".join(lword[:8]) + " ... " + " ".join(lword[-5:]) if len(lword) > 14 else sent
                if w > hard_words:
                    lfail_len.append(f"L{idx} [{w}w] [FAIL] {preview}")
                elif w > warn_words:
                    lwarn_len.append(f"L{idx} [{w}w] [WARN] {preview}")

                # Dense clause-chain heuristic (exclude pure numeric/page-line list commas)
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

    # Low-burstiness check: >=4 consecutive sentences above streak_words
    streak = 0
    lstreak: list[str] = []
    for idx, w, _ in lsent:
        if w > streak_words:
            streak += 1
            if streak == 4:
                lstreak.append(f"L{idx}: 4+ consecutive sentences > {streak_words}w")
        else:
            streak = 0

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
    }


def run_self_test() -> int:
    """Verify tokenizer edge cases, Obsidian HTML safety, and banned-word enforcement."""
    print("================ ▶️ Running built-in self-test for check_academic_prose.py")
    # 1. Unit period '1000 K. Next' must split into 2 sentences, while 'J. Pei' & 'Fig. 1.' must not
    s_masked = mask_academic_text(
        "As shown in Fig. 1(a), J. Pei et al. found 0.6 meV/atom up to 1000 K. Next, we compare Cu and Ag."
    )
    ls = split_sentences(s_masked)
    assert len(ls) == 2, f"Expected 2 sentences, got {len(ls)}: {ls}"
    assert ls[1].startswith("Next,"), f"Failed split after '1000 K.': {ls}"

    # 2. URL trailing paren/period must not swallow next sentence
    s_url = mask_academic_text("See our prior work (https://doi.org/10.1016/j.actamat.2026.122000). Next sentence here.")
    ls_url = split_sentences(s_url)
    assert len(ls_url) == 2, f"Expected 2 sentences after DOI URL, got {len(ls_url)}: {ls_url}"

    # 3. Verbatim AM 2026 quote with banned/long text must be masked safely
    s_q = mask_academic_text(
        'Short intro. “<i>This verbatim quote delves intricately into pivotal nuances; however — long text.</i>” (https://doi.org/10.1000/xyz) Next short sentence.'
    )
    ls_q = split_sentences(s_q)
    assert len(ls_q) == 2, f"Expected 2 outer sentences around quote, got {len(ls_q)}: {ls_q}"

    # 4. End-to-end temp file test: catch raw $ inside span, unbalanced span, banned word, and >45w sentence
    with tempfile.TemporaryDirectory(prefix="prose-qa-") as tmp:
        p_bad = Path(tmp) / "bad.md"
        p_bad.write_text(
            '<span style="color:#D93025">Bad $x$ inside span</span>\n'
            'We delve into this pivotal topic; moreover, '
            + " ".join(["word"] * 45)
            + ".\n",
            encoding="utf-8",
        )
        dict_bad = check_prose_document(p_bad, mode="rl", scope="all", warn_words=35, hard_words=45)
        assert len(dict_bad["lstruct_err"]) >= 1, "Failed to catch raw $ inside red span"
        assert len(dict_bad["lbanned"]) >= 3, f"Failed to catch banned words/semicolon: {dict_bad['lbanned']}"
        assert len(dict_bad["lfail_len"]) == 1, f"Failed to catch >45w sentence: {dict_bad['lfail_len']}"

        p_ok = Path(tmp) / "ok.md"
        p_ok.write_text(
            '<span style="color:#2F5496"><i>Reviewer mentions loading; delve — Ref. [1].</i></span>\n\n'
            '**Response:** <span style="color:#D93025">We agree with your observation.</span> '
            'The barrier drops from $55.0$ to $16.6\\text{ meV/atom}$.\n\n'
            '<u><span style="color:#D93025">To comply with your suggestion, we revised Section 3.1 </span></u>'
            '<u><span style="color:#0B8043">(Page 9, Lines 263–267)</span></u>'
            '<u><span style="color:#D93025">.</span></u>\n',
            encoding="utf-8",
        )
        dict_ok = check_prose_document(p_ok, mode="rl", scope="all", warn_words=35, hard_words=45)
        assert not dict_ok["lstruct_err"] and not dict_ok["lbanned"] and not dict_ok["lfail_len"], f"Unexpected errors: {dict_ok}"

    print("✅ All 5 built-in self-test assertions passed.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deterministic academic prose rhythm & hard-rule QA linter (zero external deps)."
    )
    parser.add_argument("path", nargs="?", default=None, help="Target Markdown file to audit")
    parser.add_argument(
        "-mode",
        choices=list(DICT_MODE_DEFAULTS.keys()),
        default="rl",
        help="Document preset: rl (hard=45w, DOI check) or manuscript (hard=48w)",
    )
    parser.add_argument(
        "-scope",
        choices=["all", "colored"],
        default="all",
        help="Audit all lines (all) or only colored revision lines (colored)",
    )
    parser.add_argument("-warn_words", type=int, default=0, help="Override warning sentence length threshold (default 35)")
    parser.add_argument("-hard_words", type=int, default=0, help="Override hard fail sentence length threshold (rl=45, manuscript=48)")
    parser.add_argument("-no_strict_punct", action="store_true", help="Do not fail on semicolons or em-dashes (e.g. legacy frozen drafts)")
    parser.add_argument("-self_test", action="store_true", help="Run built-in unit self-test and exit")
    return parser


### ================ check ================
args = build_parser().parse_args()
if args.self_test:
    raise SystemExit(run_self_test())
if not args.path:
    fail("Missing target Markdown path (or pass -self_test).")
path_target = Path(args.path).resolve()
if not path_target.is_file():
    fail(f"Target file not found: {path_target}")
dict_mode_cfg = DICT_MODE_DEFAULTS[args.mode]
warn_w = args.warn_words if args.warn_words > 0 else dict_mode_cfg["warn_words"]
hard_w = args.hard_words if args.hard_words > 0 else dict_mode_cfg["hard_words"]
if warn_w >= hard_w:
    fail(f"Invalid thresholds: -warn_words ({warn_w}) must be < -hard_words ({hard_w})")
### to here

### ================ prepare ================
print(
    f"================ 🔍 Academic Prose & Hard-Rule QA: {path_target.name} "
    f"(mode={args.mode}, scope={args.scope}, target: {dict_mode_cfg['target_desc']})"
)
### to here

### ================ main ================
dict_res = check_prose_document(
    path_md=path_target,
    mode=args.mode,
    scope=args.scope,
    warn_words=warn_w,
    hard_words=hard_w,
    strict_punct=not args.no_strict_punct,
)

print(
    f"📊 prose-rhythm: {dict_res['n_sent']} sentences | mean={dict_res['mean_w']:.1f}w | "
    f"median={dict_res['med_w']:.1f}w | p90={dict_res['p90_w']}w | max={dict_res['max_w']}w | "
    f"sd={dict_res['sd_w']:.1f}w | >{warn_w}w={len(dict_res['lwarn_len'])} | >{hard_w}w={len(dict_res['lfail_len'])}"
)
print(
    f"📊 hard-checks : struct_errs={len(dict_res['lstruct_err'])} | banned/punct={len(dict_res['lbanned'])} | "
    f"dense_clause={len(dict_res['ldense'])} | low_burstiness={len(dict_res['lstreak'])}"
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
    print(f"\n⚠️  OVER WARN LIMIT ({warn_w + 1}-{hard_w}w):")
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

has_fail = bool(dict_res["lstruct_err"] or dict_res["lbanned"] or dict_res["lfail_len"])
if has_fail:
    print("❌ QA FAILED: fix structural, banned/punctuation, or hard sentence-length violations above.")
    raise SystemExit(1)
print("🎉 QA PASSED: zero structural, banned/punctuation, or hard-limit violations.")
raise SystemExit(0)
### to here

# 手动测试样例（供参考）：
# test_args_self = ["-self_test"]
# test_args_rl   = ["Response_Letter.md", "-mode", "rl"]
# test_args_ms   = ["manuscript.md", "-mode", "manuscript", "-scope", "colored"]
