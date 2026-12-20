#!/usr/bin/env python3
"""Shared pure-stdlib Antigravity transcript, pbtxt /btw, and deja parsing primitives.

Import-only helper module shared by p-learn (cross-platform), daily-memory-hygiene
(Windows scanner), and p-daily-memory-hygiene (Windows auditor) so core parsing
rules never drift across scripts.

Functions:
    parse_iso_ts: Parse ISO-8601 timestamps with arbitrary fractional digits (Python 3.9+).
    normalize_win_path_str: Canonicalize Windows drive-letter casing to uppercase.
    normalize_ws_key: Normalize a workspace path key string while preserving sentinel labels.
    parse_file_uri: Decode a file:/// URI into a drive-normalized local pathlib.Path.
    decode_compact_arg: Unescape JSON-encoded tool arg strings from compact transcript.jsonl.
    extract_user_text: Extract verbatim <USER_REQUEST> preserving UI file/image comments and @[Quote].
    pick_turn_reply: Pick the final substantive assistant reply in one turn, skipping waiting stubs.
    strip_fenced_code_blocks: Remove markdown fenced code blocks before structural marker checks.
    parse_plearn_settled_marker: Detect standalone p-learn settled marker line above optional Fuyu status.
    resolve_transcript_path: Locate transcript_full.jsonl (fallback transcript.jsonl) under brain/<cid>.
    parse_pbtxt_side_questions: Parse title and /btw side_question_cascade_ids from annotations/<cid>.pbtxt.
    extract_side_questions: Extract lossless /btw turns with optional lower/upper timestamp bounds.
    get_deja_notes_path: Resolve platform-appropriate deja notes.jsonl path.
    get_forgotten_note_ids: Query active deja tombstone IDs via `deja forget --list`.
    get_deja_notes: Read active deja notes.jsonl records with line numbers and bucket counts.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

RE_USER_REQ = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.S)
RE_ADD_META = re.compile(r"<ADDITIONAL_METADATA>\s*(.*?)\s*</ADDITIONAL_METADATA>", re.S)
RE_QUOTE_BLOCK = re.compile(
    r"@\[Quote\]\s+is a \[Text Block\]:\s*\n(.*?)(?=\n@\[|\nThe user has|\nThe current local time|\Z)",
    re.S,
)
RE_PBTXT_TITLE = re.compile(r'title:"((?:\\.|[^"\\])*)"')
RE_PBTXT_SQ_ID = re.compile(r'side_question_cascade_ids:"([A-Za-z0-9_-]+)"')
RE_PBTXT_SQ_TITLE = re.compile(
    r'side_question_titles:\{key:"([A-Za-z0-9_-]+)"\s+value:"((?:\\.|[^"\\])*)"\}'
)
RE_WIN_DRIVE_PREFIX = re.compile(r"^([a-z]):([/\\])")
RE_FENCED_BLOCK = re.compile(r"(?ms)^[ \t]*(```|~~~)[^\n]*\n.*?^[ \t]*\1[ \t]*$")
RE_PLEARN_SETTLED_LINE = re.compile(r"^<!--\s*p-learn:settled(?::([A-Za-z0-9_,-]+))?\s*-->$")
SET_FUYU_MARKER = {"↩", "⋯", "✓"}


def parse_iso_ts(raw_ts: str) -> float:
    """Parse an ISO-8601 timestamp with optional space separator, Z suffix, or arbitrary fractional digits.

    Args:
        raw_ts: Raw ISO-8601 string from transcript or SQLite database.

    Returns:
        POSIX timestamp in seconds, or 0.0 when empty or unparseable.
    """
    s_raw = str(raw_ts or "").strip()
    if not s_raw:
        return 0.0
    s_norm = s_raw.replace(" ", "T")
    # Python 3.9/3.10 fromisoformat only accepts 3- or 6-digit fractional seconds.
    s_norm = re.sub(r"\.(\d+)", lambda m: "." + m.group(1)[:6].ljust(6, "0"), s_norm)
    if s_norm.endswith("Z"):
        s_norm = s_norm[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(s_norm).timestamp()
    except ValueError:
        return 0.0


def normalize_win_path_str(raw_path: str) -> str:
    """Uppercase a leading Windows drive letter so `f:\\...` and `F:\\...` never split buckets.

    Args:
        raw_path: Filesystem path string.

    Returns:
        Path string with uppercase Windows drive letter when present.
    """
    s_val = str(raw_path or "")
    return RE_WIN_DRIVE_PREFIX.sub(lambda m: m.group(1).upper() + ":" + m.group(2), s_val)


def normalize_ws_key(ws_key: str) -> str:
    """Normalize a workspace grouping key string while preserving non-path labels such as '(无工作区)'.

    Args:
        ws_key: Raw workspace key string.

    Returns:
        Normalized workspace key string.
    """
    s_key = str(ws_key or "").strip()
    if not s_key or s_key.startswith("("):
        return s_key
    return normalize_win_path_str(str(Path(normalize_win_path_str(s_key))))


def parse_file_uri(raw_uri: str) -> Path | None:
    """Decode a file:/// URI into a drive-normalized local pathlib.Path.

    Args:
        raw_uri: URI string such as `file:///f%3A/scratch/ai_agent`.

    Returns:
        Normalized local Path, or None if invalid.
    """
    s_raw = str(raw_uri or "").strip()
    if not s_raw.startswith("file://"):
        return None
    parsed = urlparse(s_raw)
    s_path = unquote(parsed.path or "")
    if re.match(r"^/[A-Za-z]:", s_path):
        s_path = s_path[1:]
    if not s_path:
        return None
    try:
        return Path(normalize_win_path_str(s_path))
    except OSError:
        return None


def decode_compact_arg(raw_text: str) -> str:
    """Unescape JSON-encoded tool arg strings from compact transcript.jsonl while preserving full transcripts.

    Args:
        raw_text: Raw tool argument string from transcript.jsonl or transcript_full.jsonl.

    Returns:
        Unwrapped, unescaped argument string.
    """
    s_val = str(raw_text or "").strip()
    if len(s_val) >= 2 and s_val[0] == '"' and s_val[-1] == '"':
        try:
            decoded = json.loads(s_val)
            if isinstance(decoded, str):
                return decoded.strip()
        except ValueError:
            pass
    if s_val.startswith('"'):
        s_val = s_val[1:]
        if s_val.endswith('"') and not s_val.endswith('\\"'):
            s_val = s_val[:-1]
        dict_esc = {"n": "\n", "r": "", "t": "\t", '"': '"', "\\": "\\"}
        s_val = re.sub(r'\\([nrt"\\])', lambda m: dict_esc[m.group(1)], s_val)
    return s_val.strip()


def extract_user_text(raw_c: str) -> str:
    """Extract verbatim <USER_REQUEST> body while preserving UI file/image comments and @[Quote] blocks.

    Args:
        raw_c: Raw USER_INPUT content string.

    Returns:
        Cleaned, lossless user prompt text including UI comments and quote blocks when present.
    """
    s_raw = str(raw_c or "")
    match_req = RE_USER_REQ.search(s_raw)
    if not match_req:
        return RE_ADD_META.sub("", s_raw).strip()

    lpart: list[str] = []
    s_pre = s_raw[: match_req.start()].strip()
    if s_pre:
        lpre_line: list[str] = []
        for ln in s_pre.splitlines():
            s_ln = ln.strip()
            if not s_ln or s_ln in (
                "The user has left some comments on their files.",
                "Please respond to the user and take whatever actions they ask you to.",
            ):
                continue
            s_ln = re.sub(
                r"file:///[^\s.,;]+",
                lambda m: normalize_win_path_str(unquote(m.group(0)).replace("file:///", "")),
                s_ln,
            )
            lpre_line.append(s_ln)
        if lpre_line:
            lpart.append("[UI文件/图片批注]\n" + "\n".join(lpre_line))

    s_body = match_req.group(1).strip()
    if s_body:
        lpart.append(s_body)

    match_meta = RE_ADD_META.search(s_raw[match_req.end() :])
    if match_meta and "@[Quote]" in s_body:
        for idx_q, m_q in enumerate(RE_QUOTE_BLOCK.finditer(match_meta.group(1)), 1):
            q_txt = m_q.group(1).strip()
            if q_txt:
                lpart.append(f"[引用文本 #{idx_q}]\n{q_txt[:800]}")
    return "\n\n".join(lpart).strip()


def pick_turn_reply(
    lreply_no_tc: list[tuple[int, str]],
    lreply_all: list[tuple[int, str]],
) -> tuple[int, str]:
    """Pick the final substantive assistant reply inside one turn, skipping narrations and Fuyu '⋯' wait stubs.

    Args:
        lreply_no_tc: Assistant replies without tool_calls as (line_no, text) tuples.
        lreply_all: All assistant replies in the turn as (line_no, text) tuples.

    Returns:
        Selected (line_no, reply_text) tuple, or (0, "") if empty.
    """
    for lcand in (lreply_no_tc, lreply_all):
        for line_no, txt in reversed(lcand):
            s_strip = txt.strip()
            if s_strip and not s_strip.endswith("⋯"):
                return line_no, s_strip
    if lreply_no_tc:
        return lreply_no_tc[-1]
    if lreply_all:
        return lreply_all[-1]
    return 0, ""


def strip_fenced_code_blocks(text: str) -> str:
    """Strip fenced markdown code blocks so code examples never trigger structural reply markers.

    Args:
        text: Markdown reply text.

    Returns:
        Text with fenced code blocks removed.
    """
    return RE_FENCED_BLOCK.sub("", str(text or ""))


def parse_plearn_settled_marker(reply_text: str) -> tuple[bool, list[str]]:
    """Detect a standalone p-learn settled marker line at the end of a reply (allowing 1 trailing Fuyu status line).

    Accepts both `<!-- p-learn:settled -->` and `<!-- p-learn:settled:id1,id2 -->` only when placed
    alone on the final non-empty line (or directly above a trailing single-char Fuyu status marker
    `↩` / `⋯` / `✓`), outside fenced code blocks. Prose mentions, inline backticks, or code blocks
    never match.

    Args:
        reply_text: Final substantive assistant reply for one turn.

    Returns:
        Tuple of (is_settled, list_of_extra_settled_cids).
    """
    s_clean = strip_fenced_code_blocks(reply_text)
    lline = [ln.strip() for ln in s_clean.splitlines() if ln.strip()]
    if not lline:
        return False, []
    # Allow the Fuyu single-character reply status marker on the very last line.
    if lline[-1] in SET_FUYU_MARKER:
        lline = lline[:-1]
    if not lline:
        return False, []
    match = RE_PLEARN_SETTLED_LINE.match(lline[-1])
    if not match:
        return False, []
    raw_ids = match.group(1) or ""
    lextra = [tok.strip() for tok in raw_ids.split(",") if tok.strip()]
    return True, lextra


def resolve_transcript_path(path_brain: Path, cid: str) -> Path | None:
    """Locate transcript_full.jsonl (preferred) or transcript.jsonl under brain/<cid>.

    Args:
        path_brain: Root brain directory (e.g. ~/.gemini/antigravity/brain).
        cid: Conversation UUID string.

    Returns:
        Existing transcript Path, or None if missing.
    """
    path_logs = path_brain / cid / ".system_generated" / "logs"
    for name in ("transcript_full.jsonl", "transcript.jsonl"):
        path_cand = path_logs / name
        if path_cand.is_file():
            return path_cand
    return None


def parse_pbtxt_side_questions(path_app_data: Path, cid: str) -> dict:
    """Parse session title and /btw side_question_cascade_ids from annotations/<cid>.pbtxt.

    Args:
        path_app_data: Antigravity app data root (e.g. ~/.gemini/antigravity).
        cid: Conversation UUID string.

    Returns:
        Dict containing keys 'title', 'lside' (list of {'id', 'title'}), and 'pbtxt_exists'.
    """
    path_pb = path_app_data / "annotations" / f"{cid}.pbtxt"
    dict_res: dict = {"title": "", "lside": [], "pbtxt_exists": path_pb.is_file()}
    if not path_pb.is_file():
        return dict_res
    s_text = path_pb.read_text(encoding="utf-8", errors="replace")
    m_title = RE_PBTXT_TITLE.search(s_text)
    if m_title:
        dict_res["title"] = m_title.group(1).replace('\\"', '"')
    dict_sq_title = {
        m.group(1): m.group(2).replace('\\"', '"') for m in RE_PBTXT_SQ_TITLE.finditer(s_text)
    }
    lseen: list[str] = []
    for m_id in RE_PBTXT_SQ_ID.finditer(s_text):
        sq_id = m_id.group(1)
        if sq_id not in lseen:
            lseen.append(sq_id)
            dict_res["lside"].append({"id": sq_id, "title": dict_sq_title.get(sq_id, "")})
    return dict_res


def extract_side_questions(
    path_brain: Path,
    cid: str,
    prev_mtime: float = 0.0,
    before_ts: float = 0.0,
    include_empty: bool = False,
) -> list[dict]:
    """Extract lossless /btw side-question turns referenced by annotations/<cid>.pbtxt.

    Args:
        path_brain: Brain directory whose parent holds annotations/<cid>.pbtxt.
        cid: Parent conversation ID.
        prev_mtime: Optional exclusive lower timestamp bound (skips turns <= prev_mtime + 1s).
        before_ts: Optional inclusive upper timestamp bound (stops reading after before_ts).
        include_empty: If True, keep placeholder entries when a referenced /btw transcript is missing.

    Returns:
        List of side-question dicts with keys 'id', 'title', 'ts_max', and 'lturn'.
    """
    dict_pb = parse_pbtxt_side_questions(path_brain.parent, cid)
    lside_out: list[dict] = []
    for dict_sq in dict_pb["lside"]:
        sq_id = dict_sq["id"]
        path_sq = resolve_transcript_path(path_brain, sq_id)
        if path_sq is None:
            if include_empty:
                lside_out.append({"id": sq_id, "title": dict_sq["title"], "ts_max": 0.0, "lturn": []})
            continue
        lsq_turn: list[dict] = []
        dict_sq_cur: dict | None = None
        for lno, ln in enumerate(path_sq.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if not ln.strip():
                continue
            try:
                dict_o = json.loads(ln)
            except json.JSONDecodeError:
                continue
            ts_o = parse_iso_ts(str(dict_o.get("created_at") or ""))
            if before_ts > 0.0 and ts_o > before_ts:
                break
            st_o = str(dict_o.get("type", ""))
            if st_o == "USER_INPUT":
                ut = extract_user_text(str(dict_o.get("content") or ""))
                if ut:
                    dict_sq_cur = {
                        "turn_idx": len(lsq_turn) + 1,
                        "ts_max": ts_o,
                        "u_text": ut,
                        "lreply_no_tc": [],
                        "lreply_all": [],
                    }
                    lsq_turn.append(dict_sq_cur)
            elif dict_sq_cur is not None:
                if ts_o > dict_sq_cur["ts_max"]:
                    dict_sq_cur["ts_max"] = ts_o
                if st_o == "PLANNER_RESPONSE":
                    txt_o = str(dict_o.get("content") or "").strip()
                    ltc_o = dict_o.get("tool_calls") or []
                    if txt_o:
                        dict_sq_cur["lreply_all"].append((lno, txt_o))
                        if not ltc_o:
                            dict_sq_cur["lreply_no_tc"].append((lno, txt_o))
        lturn_clean: list[dict] = []
        sq_ts_max = 0.0
        for dict_st in lsq_turn:
            if prev_mtime > 0.0 and dict_st["ts_max"] > 0.0 and dict_st["ts_max"] <= prev_mtime + 1.0:
                continue
            if dict_st["ts_max"] > sq_ts_max:
                sq_ts_max = dict_st["ts_max"]
            _, at = pick_turn_reply(dict_st["lreply_no_tc"], dict_st["lreply_all"])
            lturn_clean.append(
                {
                    "turn_idx": dict_st["turn_idx"],
                    "ts_max": dict_st["ts_max"],
                    "u_text": dict_st["u_text"],
                    "a_text": at,
                }
            )
        if lturn_clean:
            lside_out.append(
                {
                    "id": sq_id,
                    "title": dict_sq["title"],
                    "ts_max": sq_ts_max,
                    "lturn": lturn_clean,
                }
            )
    return lside_out


def get_deja_notes_path() -> Path:
    """Resolve the platform-appropriate deja notes.jsonl path.

    Returns:
        Resolved Path to notes.jsonl (may not exist on machines without deja).
    """
    s_appdata = os.environ.get("APPDATA")
    if s_appdata:
        return (Path(s_appdata) / "deja" / "notes.jsonl").resolve()
    path_mac = Path.home() / "Library" / "Application Support" / "deja" / "notes.jsonl"
    if path_mac.is_file():
        return path_mac.resolve()
    return (Path.home() / ".local" / "share" / "deja" / "notes.jsonl").resolve()


def get_forgotten_note_ids() -> set[str]:
    """Query `deja forget --list` and return active note tombstones (ignoring dead ones).

    Returns:
        Set of active tombstone keys like `deja:deja-2026-12-18-scratch-ai_agent`.
    """
    path_deja = Path(r"D:\software\ai\deja-vu\deja.exe")
    lcmd = [str(path_deja) if path_deja.exists() else "deja", "forget", "--list"]
    try:
        proc = subprocess.run(
            lcmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()
    set_id: set[str] = set()
    for ln in proc.stdout.splitlines():
        s_ln = ln.strip()
        if not s_ln.startswith("deja:deja-") or "suppresses nothing" in s_ln:
            continue
        set_id.add(s_ln.split("\t", 1)[0].split()[0])
    return set_id


def get_deja_notes(
    path_notes: Path | None = None,
    set_forgotten: set[str] | None = None,
    tz: timezone | None = None,
    before_ts: float = 0.0,
) -> list[dict]:
    """Read active deja notes.jsonl records with line numbers, timestamps, full text, and bucket counts.

    Args:
        path_notes: Explicit path to notes.jsonl; defaults to platform location.
        set_forgotten: Optional preloaded tombstone set (skips spawning deja CLI when supplied).
        tz: Optional timezone override for local-date bucketing (defaults to system local time).
        before_ts: Optional upper timestamp bound; notes strictly newer than before_ts are excluded.

    Returns:
        List of dicts with keys 'line_no', 'day_str', 'ts_val', 'proj', 'note_key', 'bucket_cnt', 'text'.
    """
    path_use = path_notes if path_notes is not None else get_deja_notes_path()
    if not path_use.is_file():
        return []
    set_skip = set_forgotten if set_forgotten is not None else get_forgotten_note_ids()
    lrec: list[dict] = []
    dict_bucket_cnt: dict[str, int] = {}
    for line_no, ln in enumerate(path_use.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if not ln.strip():
            continue
        try:
            dict_n = json.loads(ln)
        except json.JSONDecodeError:
            continue
        raw_ts = str(dict_n.get("ts") or "")
        ts_val = parse_iso_ts(raw_ts)
        if before_ts > 0.0 and ts_val > before_ts:
            continue
        # deja.exe buckets notes.jsonl by local calendar date, not raw UTC date prefix.
        day_str = datetime.fromtimestamp(ts_val, tz).strftime("%Y-%m-%d") if ts_val > 0 else raw_ts[:10]
        proj = str(dict_n.get("project") or "-")
        note_key = f"deja:deja-{day_str}-{proj.replace('/', '-')}"
        if note_key in set_skip:
            continue
        s_txt = str(dict_n.get("text") or "").strip()
        lrec.append(
            {
                "line_no": line_no,
                "day_str": day_str,
                "ts_val": ts_val,
                "proj": proj,
                "note_key": note_key,
                "text": s_txt,
            }
        )
        dict_bucket_cnt[note_key] = dict_bucket_cnt.get(note_key, 0) + 1
    for dict_r in lrec:
        dict_r["bucket_cnt"] = dict_bucket_cnt[dict_r["note_key"]]
    return lrec
