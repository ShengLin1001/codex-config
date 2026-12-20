#!/usr/bin/env python3
"""Read-only lossless session evidence extractor for p-learn.

Functions:
    fail: Print error message and exit with status 1.
    warn: Print warning message to stdout.
    check_positive_int: Validate and return a positive integer parameter.
    extract_changed_window: Compute a focused diff window around the first differing span of two long lines.
    is_always_on_rule: Check whether a local rule file declares trigger: always_on in YAML frontmatter.
    is_rule_or_skill_path: Classify a read_file path as ('skill', path) or ('rule', path).
    extract_subagent_summary: Extract concise subagent report, touched files, and loaded rules/skills.
    extract_antigravity_session: Parse one Antigravity session with checkpoint eviction, /btw, and subagents.
    extract_generic_transcript: Parse a Claude Code or Codex JSONL transcript passed via -transcript.
    get_git_roots: Deduplicate git repository roots from explicit paths or touched workspace files.
    get_existing_deja_notes: Read compact index of active deja notes.jsonl entries for deduplication.
    extract_git_evidence: Collect session-window git log commits and inline annotation diff hunks.
    allocate_utf8_budgets: Compute water-filling UTF-8 byte caps per turn without penalizing short replies.
    truncate_utf8_bytes: Safely trim a UTF-8 string to fit within a byte cap on character boundaries.
    build_evidence_markdown: Render all 6 evidence blocks within the configured byte budget.
    run_self_test: Assert-based unit tests covering UI comments, /btw pbtxt, checkpoints, diffs, and budgets.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

PATH_SCRIPT_DIR = Path(__file__).resolve().parent
if str(PATH_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(PATH_SCRIPT_DIR))

import agy_transcript_lib as atl  # noqa: E402

# Re-export shared primitives for callers and unit tests.
parse_iso_ts = atl.parse_iso_ts
parse_file_uri = atl.parse_file_uri
decode_compact_arg = atl.decode_compact_arg
extract_user_text = atl.extract_user_text
pick_turn_reply = atl.pick_turn_reply
parse_pbtxt_side_questions = atl.parse_pbtxt_side_questions
resolve_transcript_path = atl.resolve_transcript_path

DEFAULT_MAX_BYTES = 180_000
MAX_SUBAGENT_CHARS = 1500
MAX_GIT_DIFF_LINES_PER_COMMIT = 80
MAX_TOTAL_GIT_DIFF_LINES = 320
MAX_ERROR_ITEMS = 40
MAX_DEJA_INDEX_ITEMS = 80

RE_SUBAGENT_CID = re.compile(r'"conversationId"\s*:\s*"([0-9a-fA-F-]+)"')
RE_WS_URI = re.compile(r'"(file:///[^"]+)"')
RE_SNAPSHOT_SUBJECT = re.compile(
    r"(快照|批注|手改|comment|annotat|snapshot|review|审阅)", re.I
)
RE_INLINE_ANNO = re.compile(
    r"(%%.+?%%|【批注[^】]*】|\[批注[^\]]*\]|<!--\s*(?:PJ|批注|TODO)[^>]*-->|%\s*PJ[:：][^\n]*)",
    re.I,
)
RE_SPECIAL_IN_CMD = re.compile(
    r"((?:[A-Za-z]:[/\\]|/(?:Users|home|tmp|var|opt|mnt|Volumes)/)[^\s\"'`<>|]+?\.(?:docx|pptx|pdf))",
    re.I,
)
# Only used as fallback when a GENERIC command record omits integer exit_code.
RE_CMD_EXIT_LINE = re.compile(
    r"^(?:Created At:[^\n]*\nCompleted At:[^\n]*\n)?Command exited with code ([1-9]\d*)\.?(?:\n|$)"
)
RE_ALWAYS_ON_FRONT = re.compile(r"^\s*trigger:\s*always_on\b", re.M)
TUPLE_SPECIAL_SUFFIX = (".docx", ".pptx", ".pdf")
TUPLE_SPECIAL_NAME = ("inbox.md", "prompt.md", "prompts.md")
TUPLE_RULE_DIR_TOKEN = (
    "/.agents/rules/",
    "/.claude/rules/",
    "/.gemini/config/rules/",
    "/agy/rules/",
    "/claude/rules/",
)
TUPLE_RULE_BASENAME = ("/agents.md", "/claude.md", "/gemini.md")


def fail(msg: str) -> None:
    """Print an error message and exit immediately."""
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def warn(msg: str) -> None:
    """Print a non-fatal warning message."""
    print(f"⚠️  {msg}")


def check_positive_int(val: int, name: str) -> int:
    """Validate that an integer parameter is strictly positive."""
    if val is None or int(val) <= 0:
        fail(f"{name} 必须为正整数，收到：{val}")
    return int(val)


def extract_changed_window(s_old: str, s_new: str, pad: int = 100) -> tuple[str, str]:
    """Return a concise (+/- pad chars) window around the differing region of two long single-line paragraphs."""
    n_min = min(len(s_old), len(s_new))
    i_pre = 0
    while i_pre < n_min and s_old[i_pre] == s_new[i_pre]:
        i_pre += 1
    i_suf = 0
    while i_suf < (n_min - i_pre) and s_old[len(s_old) - 1 - i_suf] == s_new[len(s_new) - 1 - i_suf]:
        i_suf += 1
    s_o_start = max(0, i_pre - pad)
    s_o_end = min(len(s_old), len(s_old) - i_suf + pad)
    s_n_start = max(0, i_pre - pad)
    s_n_end = min(len(s_new), len(s_new) - i_suf + pad)
    o_win = ("..." if s_o_start > 0 else "") + s_old[s_o_start:s_o_end] + ("..." if s_o_end < len(s_old) else "")
    n_win = ("..." if s_n_start > 0 else "") + s_new[s_n_start:s_n_end] + ("..." if s_n_end < len(s_new) else "")
    return o_win[:360], n_win[:360]


def is_always_on_rule(s_path: str) -> bool:
    """Return True if a local rule file declares 'trigger: always_on' in YAML frontmatter."""
    try:
        path_rule = Path(s_path)
        if not path_rule.is_file():
            return False
        head = path_rule.read_text(encoding="utf-8-sig", errors="replace")[:2048]
        if not head.startswith("---"):
            return False
        end_fm = head.find("\n---", 3)
        if end_fm == -1:
            return False
        return bool(RE_ALWAYS_ON_FRONT.search(head[3:end_fm]))
    except OSError:
        return False


def is_rule_or_skill_path(s_path: str) -> tuple[str, str] | None:
    """Classify a read_file path as ('skill', path) or ('rule', path) if applicable."""
    s_norm = str(s_path or "").replace("\\", "/")
    if not s_norm:
        return None
    s_low = s_norm.lower()
    if s_low.endswith("/skill.md") or s_low == "skill.md":
        return ("skill", s_norm)
    if any(tok in s_low for tok in TUPLE_RULE_DIR_TOKEN) or s_low.endswith(TUPLE_RULE_BASENAME):
        return ("rule", s_norm)
    return None


def _extract_first_error_line(content_g: str) -> str:
    """Pick the first informative non-header output line from a failed command GENERIC record."""
    idx_out = content_g.find("Command output:")
    s_body = content_g[idx_out + len("Command output:") :] if idx_out >= 0 else content_g
    for ln_err in s_body.splitlines():
        s_cand = ln_err.strip()
        if not s_cand:
            continue
        if s_cand.startswith(("Created At:", "Completed At:", "Command exited with code ")):
            continue
        return s_cand[:160]
    return "(no output)"


def extract_subagent_summary(
    path_brain: Path,
    cid: str,
    role: str,
    type_name: str,
    before_ts: float = 0.0,
) -> dict | None:
    """Extract concise summary of one child subagent: loaded rules/skills, modified files, and final report."""
    path_tr = resolve_transcript_path(path_brain, cid)
    if path_tr is None:
        return None
    lraw = path_tr.read_text(encoding="utf-8", errors="replace").splitlines()
    step_count = 0
    lmodified: list[str] = []
    lskill_rule: list[str] = []
    lreport: list[str] = []
    lreply_final: list[str] = []
    first_ts = 0.0

    for ln in lraw:
        if not ln.strip():
            continue
        try:
            dict_obj = json.loads(ln)
        except json.JSONDecodeError:
            continue
        ts_val = parse_iso_ts(str(dict_obj.get("created_at") or ""))
        if first_ts == 0.0 and ts_val > 0.0:
            first_ts = ts_val
        if before_ts > 0.0 and ts_val > before_ts:
            break
        step_count += 1
        if dict_obj.get("type") != "PLANNER_RESPONSE":
            continue
        txt = str(dict_obj.get("content") or "").strip()
        ltc = dict_obj.get("tool_calls") or []
        if txt and not ltc and not txt.endswith("⋯"):
            lreply_final.append(txt)
        for tc in ltc:
            tname = str(tc.get("name", ""))
            dict_args = tc.get("args") or {}
            if tname in ("write_file", "edit_file"):
                fp = decode_compact_arg(str(dict_args.get("Path") or ""))
                if fp and fp not in lmodified:
                    lmodified.append(fp)
            elif tname == "read_file":
                fp = decode_compact_arg(str(dict_args.get("Path") or ""))
                cls = is_rule_or_skill_path(fp)
                if cls:
                    tag = (
                        f"{cls[0]}:{Path(cls[1]).parent.name}/{Path(cls[1]).name}"
                        if cls[0] == "skill"
                        else f"{cls[0]}:{Path(cls[1]).name}"
                    )
                    if tag not in lskill_rule:
                        lskill_rule.append(tag)
            elif tname == "send_message":
                msg = decode_compact_arg(str(dict_args.get("Message") or ""))
                if msg:
                    lreport.append(msg)

    if before_ts > 0.0 and first_ts > before_ts:
        return None

    s_final = lreport[-1] if lreport else (lreply_final[-1] if lreply_final else "")
    if len(s_final) > MAX_SUBAGENT_CHARS:
        s_final = s_final[:MAX_SUBAGENT_CHARS].rstrip() + "\n...[已截断]"

    return {
        "id": cid,
        "role": role or "(未标注角色)",
        "type_name": type_name or "subagent",
        "steps": step_count,
        "lskill_rule": lskill_rule,
        "lmodified": lmodified[:12],
        "report": s_final,
    }


def extract_antigravity_session(
    path_app_data: Path,
    cid: str,
    max_step: int = -1,
    before_ts: float = 0.0,
) -> dict:
    """Parse one Antigravity session, including UI comments, checkpoints, /btw side questions, and subagents."""
    path_brain = path_app_data / "brain"
    path_tr = resolve_transcript_path(path_brain, cid)
    if path_tr is None:
        fail(f"未找到会话 {cid} 的 transcript：{path_brain / cid}")

    dict_pb = parse_pbtxt_side_questions(path_app_data, cid)
    lraw = path_tr.read_text(encoding="utf-8", errors="replace").splitlines()

    lturn: list[dict] = []
    dict_cur: dict | None = None
    lcheckpoint: list[tuple[int, str]] = []
    dict_loaded: dict[str, dict] = {}
    lremember: list[tuple[int, str]] = []
    lerror: list[tuple[int, str]] = []
    lsub_meta: list[dict] = []
    lpending_sub: list[tuple[int, str, str]] = []
    lbatch_tc: list[tuple[str, str]] = []
    lpending_cmd: list[str] = []
    lws_path: list[Path] = []
    ltouched: list[str] = []
    lspecial: list[str] = []
    ts_min = 0.0
    ts_max = 0.0

    for line_no, ln in enumerate(lraw, 1):
        if not ln.strip():
            continue
        try:
            dict_obj = json.loads(ln)
        except json.JSONDecodeError:
            continue
        step_idx = int(dict_obj.get("step_index", -1))
        if max_step >= 0 and step_idx > max_step:
            break
        s_ts = str(dict_obj.get("created_at") or "")
        ts_val = parse_iso_ts(s_ts)
        if before_ts > 0.0 and ts_val > before_ts:
            break
        if ts_val > 0.0:
            if ts_min == 0.0 or ts_val < ts_min:
                ts_min = ts_val
            if ts_val > ts_max:
                ts_max = ts_val

        stype = str(dict_obj.get("type", ""))
        if stype == "CHECKPOINT":
            lcheckpoint.append((step_idx, s_ts))
            continue
        if stype == "ERROR_MESSAGE":
            err = str(dict_obj.get("error") or dict_obj.get("content") or "").strip()
            if err and len(lerror) < MAX_ERROR_ITEMS:
                lerror.append((step_idx, err.splitlines()[0][:200]))
            continue
        if stype == "GENERIC":
            content_g = str(dict_obj.get("content") or "")
            raw_ec = dict_obj.get("exit_code")
            has_int_ec = isinstance(raw_ec, int) and not isinstance(raw_ec, bool)
            if dict_obj.get("status") == "ERROR":
                err = str(dict_obj.get("error") or content_g).strip()
                if err and len(lerror) < MAX_ERROR_ITEMS:
                    if "denied by pre-tool hook" in err or not lbatch_tc:
                        s_ctx = ""
                    elif len(lbatch_tc) == 1:
                        s_ctx = f" [{lbatch_tc[0][1]}]"
                    else:
                        s_ctx = f" [batch: {len(lbatch_tc)} tools]"
                    lerror.append((step_idx, err.splitlines()[0][:200] + s_ctx))
            elif has_int_ec:
                cmd_ctx = lpending_cmd.pop(0) if lpending_cmd else ""
                if raw_ec != 0 and len(lerror) < MAX_ERROR_ITEMS:
                    s_first = _extract_first_error_line(content_g)
                    s_ctx = f" [{cmd_ctx}]" if cmd_ctx else (
                        f" [{lbatch_tc[0][1]}]" if len(lbatch_tc) == 1 else (f" [batch: {len(lbatch_tc)} tools]" if lbatch_tc else "")
                    )
                    lerror.append((step_idx, f"exit={raw_ec}: {s_first}{s_ctx}"))
            else:
                # Fallback ONLY when exit_code is absent; never match read_file outputs ('Showing lines ...').
                m_exit = RE_CMD_EXIT_LINE.match(content_g)
                if m_exit and len(lerror) < MAX_ERROR_ITEMS:
                    cmd_ctx = lpending_cmd.pop(0) if lpending_cmd else ""
                    s_first = _extract_first_error_line(content_g[m_exit.end() :])
                    s_ctx = f" [{cmd_ctx}]" if cmd_ctx else (
                        f" [{lbatch_tc[0][1]}]" if len(lbatch_tc) == 1 else (f" [batch: {len(lbatch_tc)} tools]" if lbatch_tc else "")
                    )
                    lerror.append((step_idx, f"exit={m_exit.group(1)}: {s_first}{s_ctx}"))
            if "Created the following subagent:" in content_g:
                m_cid = RE_SUBAGENT_CID.search(content_g)
                if m_cid:
                    sub_cid = m_cid.group(1)
                    role, tname = ("", "")
                    if lpending_sub:
                        _, role, tname = lpending_sub.pop(0)
                    lsub_meta.append({"id": sub_cid, "role": role, "type_name": tname, "step": step_idx})
                for m_uri in RE_WS_URI.finditer(content_g):
                    s_u = m_uri.group(1)
                    if "/brain/" in s_u:
                        continue
                    path_u = parse_file_uri(s_u)
                    if path_u and path_u not in lws_path:
                        lws_path.append(path_u)
            continue

        if stype == "USER_INPUT":
            u_txt = extract_user_text(str(dict_obj.get("content") or ""))
            if not u_txt:
                continue
            dict_cur = {
                "turn_idx": len(lturn) + 1,
                "step_index": step_idx,
                "created_at": s_ts,
                "u_text": u_txt,
                "lreply_no_tc": [],
                "lreply_all": [],
            }
            lturn.append(dict_cur)
            continue

        if stype == "PLANNER_RESPONSE" and dict_cur is not None:
            txt = str(dict_obj.get("content") or "").strip()
            ltc = dict_obj.get("tool_calls") or []
            if txt:
                dict_cur["lreply_all"].append((line_no, txt))
                if not ltc:
                    dict_cur["lreply_no_tc"].append((line_no, txt))
            if ltc:
                lbatch_tc = []
                lpending_cmd = []
            for tc in ltc:
                tname = str(tc.get("name", ""))
                dict_args = tc.get("args") or {}
                s_raw_target = (
                    dict_args.get("Path") or dict_args.get("CommandLine") or dict_args.get("q") or ""
                )
                s_target = decode_compact_arg(str(s_raw_target)).replace("\n", " ")[:120]
                if tname:
                    s_desc = f"{tname}({s_target})" if s_target else tname
                    lbatch_tc.append((tname, s_desc))
                    if tname == "run_command":
                        lpending_cmd.append(s_desc)
                if tname == "run_command":
                    s_cmd = decode_compact_arg(str(dict_args.get("CommandLine") or ""))
                    for m_sp in RE_SPECIAL_IN_CMD.finditer(s_cmd):
                        fp_sp = m_sp.group(1)
                        if fp_sp not in lspecial:
                            lspecial.append(fp_sp)
                if tname == "invoke_subagent":
                    lpending_sub.append(
                        (
                            step_idx,
                            decode_compact_arg(str(dict_args.get("Role") or "")),
                            decode_compact_arg(str(dict_args.get("TypeName") or "")),
                        )
                    )
                elif tname in ("read_file", "write_file", "edit_file"):
                    fp = decode_compact_arg(str(dict_args.get("Path") or ""))
                    if fp:
                        if fp not in ltouched:
                            ltouched.append(fp)
                        low_name = Path(fp).name.lower()
                        if (
                            low_name.endswith(TUPLE_SPECIAL_SUFFIX) or low_name in TUPLE_SPECIAL_NAME
                        ) and fp not in lspecial:
                            lspecial.append(fp)
                        if tname == "read_file":
                            cls = is_rule_or_skill_path(fp)
                            if cls:
                                key = cls[1]
                                dict_entry = dict_loaded.setdefault(
                                    key, {"kind": cls[0], "path": key, "lstep": []}
                                )
                                if step_idx not in dict_entry["lstep"]:
                                    dict_entry["lstep"].append(step_idx)
                elif tname == "mcp_deja_deja" and "remember" in str(dict_args.get("mode") or ""):
                    q_txt = decode_compact_arg(str(dict_args.get("q") or ""))[:240]
                    if q_txt:
                        lremember.append((step_idx, q_txt))

    # Build final turn list and compute checkpoint eviction flags on loaded skills/rules.
    lturn_out: list[dict] = []
    for dict_t in lturn:
        _, a_txt = pick_turn_reply(dict_t["lreply_no_tc"], dict_t["lreply_all"])
        lturn_out.append(
            {
                "turn_idx": dict_t["turn_idx"],
                "step_index": dict_t["step_index"],
                "created_at": dict_t["created_at"],
                "u_text": dict_t["u_text"],
                "a_text": a_txt,
            }
        )

    lcp_steps = [st for st, _ in lcheckpoint]
    lloaded_out: list[dict] = []
    for dict_e in dict_loaded.values():
        last_st = max(dict_e["lstep"])
        always_on = dict_e["kind"] == "rule" and is_always_on_rule(dict_e["path"])
        evicted_cnt = 0 if always_on else sum(1 for cp_st in lcp_steps if cp_st > last_st)
        lloaded_out.append(
            {
                "kind": dict_e["kind"],
                "path": dict_e["path"],
                "lstep": dict_e["lstep"],
                "always_on": always_on,
                "evicted_by_checkpoints": evicted_cnt,
            }
        )
    lloaded_out.sort(key=lambda x: (x["kind"], x["path"]))

    # Extract /btw side-question sessions via shared primitive.
    lside_out = atl.extract_side_questions(path_brain, cid, before_ts=before_ts, include_empty=True)

    # Extract subagents spawned before cutoff.
    lsub_out: list[dict] = []
    set_sub_seen: set[str] = set()
    for dict_sm in lsub_meta:
        if dict_sm["id"] in set_sub_seen:
            continue
        set_sub_seen.add(dict_sm["id"])
        dict_sum = extract_subagent_summary(
            path_brain, dict_sm["id"], dict_sm["role"], dict_sm["type_name"], before_ts=before_ts
        )
        if dict_sum is not None:
            lsub_out.append(dict_sum)

    return {
        "harness": "antigravity",
        "id": cid,
        "title": dict_pb["title"],
        "path_transcript": str(path_tr),
        "total_lines": len(lraw),
        "ts_min": ts_min,
        "ts_max": ts_max,
        "lcheckpoint": lcheckpoint,
        "lloaded": lloaded_out,
        "lremember": lremember,
        "lerror": lerror,
        "lturn": lturn_out,
        "lside": lside_out,
        "lsubagent": lsub_out,
        "lws_path": lws_path,
        "ltouched": ltouched,
        "lspecial": lspecial,
    }


def extract_generic_transcript(path_tr: Path, before_ts: float = 0.0) -> dict:
    """Parse an explicitly supplied Claude Code or Codex JSONL transcript."""
    if not path_tr.is_file():
        fail(f"指定的 transcript 文件不存在：{path_tr}")
    lraw = path_tr.read_text(encoding="utf-8", errors="replace").splitlines()
    lturn: list[dict] = []
    dict_cur: dict | None = None
    harness = "claude_or_codex"
    ts_min = 0.0
    ts_max = 0.0

    for ln in lraw:
        if not ln.strip():
            continue
        try:
            dict_obj = json.loads(ln)
        except json.JSONDecodeError:
            continue
        s_ts = str(dict_obj.get("timestamp") or dict_obj.get("created_at") or "")
        ts_val = parse_iso_ts(s_ts)
        if before_ts > 0.0 and ts_val > before_ts:
            break
        if ts_val > 0.0:
            ts_min = ts_val if ts_min == 0.0 else min(ts_min, ts_val)
            ts_max = max(ts_max, ts_val)

        stype = str(dict_obj.get("type") or "")
        if stype == "session_meta":
            harness = "codex"
            continue
        if stype in ("user", "assistant") and isinstance(dict_obj.get("message"), dict):
            harness = "claude_code"
            msg = dict_obj["message"]
            content = msg.get("content")
            if isinstance(content, list):
                s_txt = "\n".join(
                    str(b.get("text") or "") for b in content if isinstance(b, dict) and b.get("type") == "text"
                ).strip()
            else:
                s_txt = str(content or "").strip()
            if not s_txt:
                continue
            if stype == "user":
                dict_cur = {
                    "turn_idx": len(lturn) + 1,
                    "step_index": len(lturn) + 1,
                    "created_at": s_ts,
                    "u_text": s_txt,
                    "a_text": "",
                }
                lturn.append(dict_cur)
            elif dict_cur is not None:
                dict_cur["a_text"] = s_txt
        elif stype == "response_item" and isinstance(dict_obj.get("payload"), dict):
            harness = "codex"
            payload = dict_obj["payload"]
            role = str(payload.get("role") or "")
            lcontent = payload.get("content") or []
            s_txt = "\n".join(
                str(b.get("text") or "") for b in lcontent if isinstance(b, dict) and b.get("text")
            ).strip()
            if not s_txt:
                continue
            if role == "user":
                dict_cur = {
                    "turn_idx": len(lturn) + 1,
                    "step_index": len(lturn) + 1,
                    "created_at": s_ts,
                    "u_text": s_txt,
                    "a_text": "",
                }
                lturn.append(dict_cur)
            elif role == "assistant" and dict_cur is not None:
                dict_cur["a_text"] = s_txt

    return {
        "harness": harness,
        "id": path_tr.stem,
        "title": path_tr.name,
        "path_transcript": str(path_tr),
        "total_lines": len(lraw),
        "ts_min": ts_min,
        "ts_max": ts_max,
        "lcheckpoint": [],
        "lloaded": [],
        "lremember": [],
        "lerror": [],
        "lturn": lturn,
        "lside": [],
        "lsubagent": [],
        "lws_path": [],
        "ltouched": [],
        "lspecial": [],
    }


def get_git_roots(lpath_hint: list[Path]) -> list[Path]:
    """Resolve deduplicated git repository top-level roots from candidate directories or files."""
    lroot: list[Path] = []
    set_dir_checked: set[str] = set()
    for path_h in lpath_hint:
        path_dir = path_h if path_h.is_dir() else path_h.parent
        if not path_dir.exists():
            continue
        s_key = str(path_dir.resolve()).lower()
        if s_key in set_dir_checked:
            continue
        set_dir_checked.add(s_key)
        proc = subprocess.run(
            ["git", "-C", str(path_dir), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode == 0:
            path_top = Path(proc.stdout.strip()).resolve()
            if path_top not in lroot:
                lroot.append(path_top)
    return lroot


def get_existing_deja_notes(
    path_notes: Path | None = None,
    set_forgotten: set[str] | None = None,
    max_items: int = MAX_DEJA_INDEX_ITEMS,
    before_ts: float = 0.0,
) -> tuple[list[str], int]:
    """Read a compact tail slice of active deja notes.jsonl entries and return (lines, total_active_count)."""
    lrec = atl.get_deja_notes(path_notes=path_notes, set_forgotten=set_forgotten, before_ts=before_ts)
    lout: list[str] = []
    for dict_r in lrec:
        s_txt = re.sub(r"\s+", " ", dict_r["text"]).strip()[:120]
        bucket_tag = f" | ⚠️同桶{dict_r['bucket_cnt']}条" if dict_r["bucket_cnt"] > 1 else ""
        lout.append(f"[{dict_r['day_str']}] ({dict_r['proj']} | L{dict_r['line_no']}{bucket_tag}) {s_txt}")
    return lout[-max_items:], len(lout)


def _harvest_diff_lines(lraw_d: list[str], is_snap: bool) -> list[str]:
    """Extract all verbatim inline annotations (uncapped) plus bounded context diff hunks from one git show."""
    lsnip: list[str] = []
    lanno_only: list[str] = []
    cur_file = ""
    snip_truncated = False
    idx_d = 0
    while idx_d < len(lraw_d):
        dln = lraw_d[idx_d]
        idx_d += 1
        if dln.startswith("+++ b/"):
            cur_file = dln[6:]
            continue
        if dln.startswith(("+++ ", "--- ")):
            continue
        if not dln.startswith(("+", "-")):
            continue
        # Always harvest every verbatim inline annotation across the entire commit regardless of snip cap.
        for m_a in RE_INLINE_ANNO.finditer(dln):
            s_hit = f"[{cur_file}] {dln[0]} {m_a.group(1).strip()}"
            if s_hit not in lanno_only:
                lanno_only.append(s_hit)
        if snip_truncated:
            continue
        if not is_snap and not RE_INLINE_ANNO.search(dln):
            continue
        if (
            dln.startswith("-")
            and idx_d < len(lraw_d)
            and lraw_d[idx_d].startswith("+")
            and not lraw_d[idx_d].startswith("+++ ")
            and (len(dln) > 260 or len(lraw_d[idx_d]) > 260)
        ):
            plus_ln = lraw_d[idx_d]
            # Harvest inline annotations on the paired '+' line BEFORE consuming it with idx_d += 1.
            for m_a in RE_INLINE_ANNO.finditer(plus_ln):
                s_hit = f"[{cur_file}] + {m_a.group(1).strip()}"
                if s_hit not in lanno_only:
                    lanno_only.append(s_hit)
            s_o_win, s_n_win = extract_changed_window(dln[1:], plus_ln[1:])
            idx_d += 1
            lsnip.append(f"[{cur_file}] -{s_o_win}")
            lsnip.append(f"[{cur_file}] +{s_n_win}")
        else:
            lsnip.append(f"[{cur_file}] {dln[:280]}")
        if len(lsnip) >= MAX_GIT_DIFF_LINES_PER_COMMIT:
            lsnip.append("...[本提交上下文 diff 片段已截断，其余行内批注仍已全文摘录]")
            snip_truncated = True
    return (["# [行内批注全文摘录]"] + lanno_only if lanno_only else []) + lsnip


def extract_git_evidence(
    lpath_repo: list[Path],
    ts_min: float,
    ts_max: float,
    include_uncommitted: bool,
) -> list[dict]:
    """Collect session-window git commits and inline annotation diff hunks for each repo."""
    lres: list[dict] = []
    s_since = datetime.fromtimestamp(max(0.0, ts_min - 600.0), tz=timezone.utc).isoformat() if ts_min > 0 else ""
    s_until = datetime.fromtimestamp(ts_max + 600.0, tz=timezone.utc).isoformat() if ts_max > 0 else ""
    total_diff_lines = 0

    for path_repo in lpath_repo:
        lcmd = ["git", "-C", str(path_repo), "log", "--format=%h\t%cI\t%s"]
        if s_since:
            lcmd.append(f"--since={s_since}")
        if s_until:
            lcmd.append(f"--until={s_until}")
        proc = subprocess.run(
            lcmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
        )
        lcommit: list[dict] = []
        if proc.returncode == 0:
            for ln in proc.stdout.splitlines():
                lparts = ln.split("\t", 2)
                if len(lparts) == 3:
                    lcommit.append({"hash": lparts[0], "date": lparts[1], "subject": lparts[2]})

        lanno_hunk: list[dict] = []
        for dict_c in lcommit:
            if total_diff_lines >= MAX_TOTAL_GIT_DIFF_LINES:
                break
            is_snap = bool(RE_SNAPSHOT_SUBJECT.search(dict_c["subject"]))
            p_diff = subprocess.run(
                ["git", "-C", str(path_repo), "show", "--no-color", "--unified=1", "--format=", dict_c["hash"]],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if p_diff.returncode != 0 or not p_diff.stdout:
                continue
            lcombined = _harvest_diff_lines(p_diff.stdout.splitlines(), is_snap=is_snap)
            if lcombined:
                total_diff_lines += len(lcombined)
                lanno_hunk.append(
                    {"hash": dict_c["hash"], "subject": dict_c["subject"], "lline": lcombined}
                )

        luncommitted: list[str] = []
        if include_uncommitted:
            p_st = subprocess.run(
                ["git", "-C", str(path_repo), "status", "--porcelain"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if p_st.returncode == 0:
                luncommitted = [ln for ln in p_st.stdout.splitlines() if ln.strip()][:30]

        if lcommit or lanno_hunk or luncommitted:
            lres.append(
                {
                    "repo": str(path_repo),
                    "lcommit": lcommit,
                    "lanno_hunk": lanno_hunk,
                    "luncommitted": luncommitted,
                }
            )
    return lres


def allocate_utf8_budgets(lbytes: list[int], total_budget: int, min_cap: int = 1200) -> int:
    """Compute a water-filling UTF-8 byte cap so short replies stay lossless and only oversized replies trim.

    Args:
        lbytes: UTF-8 byte lengths of all assistant replies.
        total_budget: Available total UTF-8 bytes for all assistant replies.
        min_cap: Minimum floor byte cap per trimmed reply.

    Returns:
        0 if all replies fit losslessly; otherwise the per-reply UTF-8 byte cap.
    """
    if not lbytes or sum(lbytes) <= total_budget:
        return 0
    lsorted = sorted(lbytes)
    n_tot = len(lsorted)
    rem = max(total_budget, min_cap * n_tot)
    for idx, val in enumerate(lsorted):
        n_left = n_tot - idx
        fair = rem // n_left
        if val <= fair:
            rem -= val
        else:
            return max(min_cap, fair)
    return 0


def truncate_utf8_bytes(s_text: str, max_bytes: int) -> str:
    """Truncate a string cleanly on UTF-8 character boundaries within max_bytes."""
    raw = s_text.encode("utf-8")
    if len(raw) <= max_bytes:
        return s_text
    return raw[:max_bytes].decode("utf-8", errors="ignore").rstrip() + "\n...[A回复过长已截断]"


def build_evidence_markdown(
    lsess: list[dict],
    lgit: list[dict],
    max_bytes: int,
    max_step: int,
    s_before_ts: str,
    ldeja_notes: list[str] | None = None,
    deja_total_count: int = 0,
) -> str:
    """Render all 6 structured evidence blocks within max_bytes, preserving 100% of User/UI comments//btw."""
    lline: list[str] = [
        "# 会话蒸馏无损证据包（p-learn）",
        f"- 包含会话数：{len(lsess)}（" + ", ".join(s["id"][:8] for s in lsess) + "）",
    ]
    if max_step >= 0 or s_before_ts:
        lline.append(f"- 截断边界：`max_step={max_step}` / `before_ts={s_before_ts or '无'}`")
    lline.append("")

    # Block 1: Metadata, checkpoints, skill/rule eviction timeline, deja remember, and tool errors.
    lline.append("## 1. 会话元信息、压缩驱逐时间线与报错摘要")
    for dict_s in lsess:
        lline.append(
            f"### 会话 `{dict_s['id']}` ({dict_s['harness']}) — {dict_s['title'] or '(无标题)'}"
        )
        lline.append(
            f"- 轮数：{len(dict_s['lturn'])} | `CHECKPOINT` 次数：{len(dict_s['lcheckpoint'])}"
            + (
                "（步号：" + ", ".join(str(st) for st, _ in dict_s["lcheckpoint"]) + "）"
                if dict_s["lcheckpoint"]
                else ""
            )
            + f" | `/btw` 旁路：{len(dict_s['lside'])} | 子代理：{len(dict_s['lsubagent'])}"
        )
        if dict_s["lloaded"]:
            lline.append("- 已读取的 Skill / Rule 与压缩驱逐状态：")
            for dict_ld in dict_s["lloaded"]:
                if dict_ld.get("always_on"):
                    flag = " 🔒 always_on 常驻规则（压缩后仍自动注入，不驱逐）"
                elif dict_ld["evicted_by_checkpoints"] > 0:
                    flag = f" ⚠️ 末次加载后经历 {dict_ld['evicted_by_checkpoints']} 次 CHECKPOINT（可能被压缩驱逐）"
                else:
                    flag = " ✅ 末次加载后未再压缩"
                steps_s = ",".join(str(x) for x in dict_ld["lstep"])
                lline.append(f"  - `[{dict_ld['kind']}]` `{dict_ld['path']}` (steps: {steps_s}){flag}")
        if dict_s["lremember"]:
            lline.append("- 会话内已调用 `deja remember`：")
            for st_r, q_r in dict_s["lremember"]:
                lline.append(f"  - step {st_r}: {q_r}")
        if dict_s["lerror"]:
            lline.append(f"- 工具/门禁/系统报错（共 {len(dict_s['lerror'])} 条）：")
            for st_e, msg_e in dict_s["lerror"]:
                lline.append(f"  - step {st_e}: {msg_e}")
        lline.append("")

    # Block 2: /btw side-question sessions (placed ahead of long dialogue so it is never truncated).
    lline.append("## 2. `/btw` 旁路提问记录")
    has_side = False
    for dict_s in lsess:
        if dict_s["harness"] != "antigravity":
            lline.append(f"- `{dict_s['id']}`：⚠️ 本端（{dict_s['harness']}）无持久化 `/btw` 旁路日志，无法从磁盘回溯。")
            has_side = True
            continue
        for dict_sq in dict_s["lside"]:
            has_side = True
            lline.append(f"### 旁路 `{dict_sq['id'][:8]}` — {dict_sq['title'] or '(无标题)'}")
            for dict_t in dict_sq["lturn"]:
                lline.append(f"- **U#{dict_t['turn_idx']}**: {dict_t['u_text']}")
                if dict_t["a_text"]:
                    lline.append(f"- **A#{dict_t['turn_idx']}**: {dict_t['a_text'][:1800]}")
            lline.append("")
    if not has_side:
        lline.append("- (本会话无 `side_question_cascade_ids` 旁路记录)")
        lline.append("")

    # Block 3: Subagent summaries.
    lline.append("## 3. 附挂子代理汇报与已读规范")
    has_sub = False
    for dict_s in lsess:
        for dict_sub in dict_s["lsubagent"]:
            has_sub = True
            rules_s = ", ".join(dict_sub["lskill_rule"]) if dict_sub["lskill_rule"] else "(未读取任何 Skill/Rule)"
            lline.append(
                f"### 子代理 `{dict_sub['id'][:8]}` [{dict_sub['type_name']} / {dict_sub['role']}] ({dict_sub['steps']} 步)"
            )
            lline.append(f"- 已读规范：{rules_s}")
            if dict_sub["lmodified"]:
                lline.append("- 改动文件：" + ", ".join(f"`{p}`" for p in dict_sub["lmodified"]))
            if dict_sub["report"]:
                lline.append("- 汇报摘要：\n" + dict_sub["report"])
            lline.append("")
    if not has_sub:
        lline.append("- (无附挂子代理)")
        lline.append("")

    # Block 4: Git timeline & annotation snapshots.
    lline.append("## 4. 会话时间窗 Git 提交与行内批注快照")
    if not lgit:
        lline.append("- (未检测到关联 Git 仓库或时间窗内无提交)")
        lline.append("")
    for dict_g in lgit:
        lline.append(f"### 仓库 `{dict_g['repo']}`")
        for dict_c in dict_g["lcommit"]:
            lline.append(f"- `{dict_c['hash']}` {dict_c['date']} — {dict_c['subject']}")
        for dict_h in dict_g["lanno_hunk"]:
            lline.append(f"#### 批注/快照 Diff：`{dict_h['hash']}` {dict_h['subject']}")
            lline.append("```diff")
            lline.extend(dict_h["lline"])
            lline.append("```")
        if dict_g["luncommitted"]:
            lline.append("- 当前工作区未提交文件（注意：可能含并行会话改动，勿武断归因于本会话用户手改）：")
            for u_ln in dict_g["luncommitted"]:
                lline.append(f"  - `{u_ln}`")
        lline.append("")

    # Block 5: Special touched files reminder & recent deja index.
    lspecial_all: list[str] = []
    for dict_s in lsess:
        for fp in dict_s["lspecial"]:
            if fp not in lspecial_all:
                lspecial_all.append(fp)
    lline.append("## 5. 触达的特殊文档提醒（按需另查）与近期有效 `deja` 笔记索引（去重参考）")
    if lspecial_all:
        for fp in lspecial_all:
            lline.append(f"- `{fp}`")
    else:
        lline.append("- (无 `.docx`/`.pptx`/`.pdf`/`inbox.md` 触达记录)")
    if ldeja_notes:
        n_tot_show = deja_total_count or len(ldeja_notes)
        lline.append(
            f"- 近期有效 `deja` 笔记（仅末 {len(ldeja_notes)} / 总 {n_tot_show} 条；拟落 `deja` 前仍**必须**跑 `deja(mode=\"recall\")` 覆盖早期记录）："
        )
        for s_note in ldeja_notes:
            lline.append(f"  - {s_note}")
    lline.append("")

    # Block 6: Full lossless U+A main dialogue (water-filling UTF-8 trim on assistant prose ONLY if exceeded).
    lline.append("## 6. 主对话无损记录（含 `<USER_REQUEST>` 前 UI 批注）")
    head_bytes = len("\n".join(lline).encode("utf-8"))
    rem_bytes = max(30_000, max_bytes - head_bytes)

    total_u_bytes = sum(len(t["u_text"].encode("utf-8")) + 80 for s in lsess for t in s["lturn"])
    avail_a_bytes = max(12_000, rem_bytes - total_u_bytes)
    la_bytes = [len(t["a_text"].encode("utf-8")) for s in lsess for t in s["lturn"]]
    a_cap_bytes = allocate_utf8_budgets(la_bytes, avail_a_bytes)

    for dict_s in lsess:
        hdr_note = (
            f"（A 回复按水填充 ≤{a_cap_bytes} UTF-8 字节裁剪，短回复与 U/UI 批注 100% 无损）"
            if a_cap_bytes
            else "（U+A 100% 无损）"
        )
        lline.append(f"### 会话 `{dict_s['id'][:8]}` 对话正文{hdr_note}")
        for dict_t in dict_s["lturn"]:
            lline.append(f"#### Turn {dict_t['turn_idx']} (step {dict_t['step_index']}, {dict_t['created_at']})")
            lline.append(f"**User**:\n{dict_t['u_text']}")
            s_a = dict_t["a_text"]
            if a_cap_bytes and len(s_a.encode("utf-8")) > a_cap_bytes:
                s_a = truncate_utf8_bytes(s_a, a_cap_bytes)
            if s_a:
                lline.append(f"**Assistant**:\n{s_a}")
            lline.append("")

    return "\n".join(lline).rstrip() + "\n"


def run_self_test() -> None:
    """Run assert-based unit tests covering UI comments, /btw, GENERIC exit_code, diff annotations, and UTF-8 budgets."""
    print("================ ▶️ 运行 dump_session_evidence.py 自测 ================")

    # 1. Preserve UI comments before <USER_REQUEST> and @[Quote] block inside metadata.
    s_ui = (
        "The user has left some comments on their files.\n\n"
        "Please respond to the user and take whatever actions they ask you to.\n\n"
        "Comments on the file file:///f%3A/proj/fig1.png.\n\n"
        "The user's comment was: 箭头太远了\n"
        "<USER_REQUEST>\n@[Quote] 做这个修改\n</USER_REQUEST>\n"
        "<ADDITIONAL_METADATA>\n@[Quote] is a [Text Block]:\n原始引用内容\n</ADDITIONAL_METADATA>"
    )
    out_ui = extract_user_text(s_ui)
    assert "[UI文件/图片批注]" in out_ui and "箭头太远了" in out_ui, f"UI 批注丢失: {out_ui}"
    assert "做这个修改" in out_ui and "原始引用内容" in out_ui, f"正文或引用丢失: {out_ui}"
    print("✅ 测试 1：UI 文件/图片批注与 @[Quote] 完整保留")

    # 2. Parse pbtxt /btw, checkpoints, always_on (with BOM), compact double-quoted paths, and GENERIC exit_code accuracy.
    with tempfile.TemporaryDirectory() as tmp:
        path_app = Path(tmp)
        cid_main = "11111111-1111-1111-1111-111111111111"
        cid_sq = "22222222-2222-2222-2222-222222222222"
        (path_app / "annotations").mkdir(parents=True)
        (path_app / "annotations" / f"{cid_main}.pbtxt").write_text(
            f'title:"主任务" side_question_cascade_ids:"{cid_sq}" '
            f'side_question_titles:{{key:"{cid_sq}" value:"旁路测试"}}\n',
            encoding="utf-8",
        )
        path_always_rule = path_app / ".agents" / "rules" / "always-rule.md"
        path_always_rule.parent.mkdir(parents=True, exist_ok=True)
        path_always_rule.write_text("---\ntrigger: always_on\ndescription: test\n---\n# always\n", encoding="utf-8-sig")

        path_main_tr = path_app / "brain" / cid_main / ".system_generated" / "logs" / "transcript.jsonl"
        path_main_tr.parent.mkdir(parents=True)
        lrec_main = [
            {"step_index": 1, "type": "USER_INPUT", "created_at": "2026-12-19T10:00:00Z", "content": "<USER_REQUEST>改一下</USER_REQUEST>"},
            {"step_index": 2, "type": "PLANNER_RESPONSE", "created_at": "2026-12-19T10:01:00Z", "content": "", "tool_calls": [
                {"name": "read_file", "args": {"Path": '"F:\\\\fake-repo\\\\agy\\\\rules\\\\model-rule.md"'}},
                {"name": "read_file", "args": {"Path": json.dumps(str(path_always_rule))}},
                {"name": "run_command", "args": {"CommandLine": '"python broken.py"'}},
            ]},
            # False-positive bait: read_file output (no exit_code) containing literal "Command exited with code 1."
            {"step_index": 2, "type": "GENERIC", "status": "DONE", "created_at": "2026-12-19T10:01:02Z",
             "content": "Created At: 2026-12-19\nCompleted At: 2026-12-19\nShowing lines 1-5\n1: Command exited with code 1.\n"},
            # Real command failure with integer exit_code=1.
            {"step_index": 2, "type": "GENERIC", "status": "DONE", "exit_code": 1, "created_at": "2026-12-19T10:01:05Z",
             "content": "Command exited with code 1.\n\nCommand output:\nSyntaxError: invalid syntax\n"},
            # Successful command whose stdout prints "Command exited with code 1." must NOT be flagged.
            {"step_index": 2, "type": "GENERIC", "status": "DONE", "exit_code": 0, "created_at": "2026-12-19T10:01:06Z",
             "content": "Command output:\nfixture text Command exited with code 1.\n"},
            {"step_index": 3, "type": "CHECKPOINT", "created_at": "2026-12-19T10:02:00Z"},
            {"step_index": 4, "type": "USER_INPUT", "created_at": "2026-12-19T10:03:00Z", "content": "<USER_REQUEST>截断后不应出现</USER_REQUEST>"},
        ]
        path_main_tr.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in lrec_main), encoding="utf-8")

        path_sq_tr = path_app / "brain" / cid_sq / ".system_generated" / "logs" / "transcript_full.jsonl"
        path_sq_tr.parent.mkdir(parents=True)
        lrec_sq = [
            {"step_index": 0, "type": "USER_INPUT", "created_at": "2026-12-19T10:01:30Z", "content": "<USER_REQUEST>旁路里定的硬规则</USER_REQUEST>"},
            {"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": "2026-12-19T10:01:40Z", "content": "已记录旁路硬规则"},
        ]
        path_sq_tr.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in lrec_sq), encoding="utf-8")

        dict_s = extract_antigravity_session(path_app, cid_main, max_step=3)
        assert len(dict_s["lturn"]) == 1, f"max_step 截断失效: {dict_s['lturn']}"
        dict_by_path = {Path(x["path"]).name: x for x in dict_s["lloaded"]}
        assert "model-rule.md" in dict_by_path and dict_by_path["model-rule.md"]["evicted_by_checkpoints"] == 1, dict_by_path
        assert dict_by_path["always-rule.md"]["always_on"] is True and dict_by_path["always-rule.md"]["evicted_by_checkpoints"] == 0, dict_by_path
        assert len(dict_s["lerror"]) == 1 and "exit=1: SyntaxError" in dict_s["lerror"][0][1] and "run_command(python broken.py)" in dict_s["lerror"][0][1], dict_s["lerror"]
        assert len(dict_s["lside"]) == 1 and "旁路里定的硬规则" in dict_s["lside"][0]["lturn"][0]["u_text"], "旁路抽取失效"
        print("✅ 测试 2：compact 引号解包、BOM always_on、exit_code 精准防误报与 /btw 抽取全部通过")

    # 3. Verify paired long-line diff captures '+' inline annotations AND annotations beyond 80-line snip cap.
    s_pre = "A" * 300
    s_old_p = s_pre + " original sentence here " + "B" * 300
    s_new_p = s_pre + " ==original sentence==%%批注：请改短句%% " + "B" * 300
    ldiff = ["+++ b/draft.md", "-" + s_old_p, "+" + s_new_p] + [f"+line {i}" for i in range(95)] + ["+尾部 %%批注：第96行也要抓到%%"]
    lharv = _harvest_diff_lines(ldiff, is_snap=True)
    s_joined = "\n".join(lharv)
    assert "%%批注：请改短句%%" in s_joined and "%%批注：第96行也要抓到%%" in s_joined, lharv
    print("✅ 测试 3：长单行配对 + 行批注与超 80 行尾部批注全文无损摘录通过")

    # 4. Verify active deja notes index skips tombstones, respects before_ts, and keeps bucket tags.
    with tempfile.TemporaryDirectory() as tmp_d:
        path_dn = Path(tmp_d) / "notes.jsonl"
        path_dn.write_text(
            json.dumps({"ts": "2026-12-18T02:00:00Z", "project": "scratch/ai_agent", "text": "旧已作废条目"}) + "\n"
            + json.dumps({"ts": "2026-12-19T02:00:00Z", "project": "scratch/ai_agent", "text": "有效缓存坑条目"}) + "\n"
            + json.dumps({"ts": "2026-12-20T02:00:00Z", "project": "scratch/ai_agent", "text": "未来条目"}) + "\n",
            encoding="utf-8",
        )
        ldn, tot = get_existing_deja_notes(
            path_dn,
            set_forgotten={"deja:deja-2026-12-18-scratch-ai_agent"},
            before_ts=parse_iso_ts("2026-12-19T12:00:00Z"),
        )
        assert tot == 1 and len(ldn) == 1 and "L2)" in ldn[0] and "有效缓存坑条目" in ldn[0], (ldn, tot)
        print("✅ 测试 4：deja 索引作废过滤与 before_ts 时间窗隔离通过")

    # 5. Verify UTF-8 water-filling budget preserves short turns while trimming only oversized turns.
    cap = allocate_utf8_budgets([300, 400, 20000, 20000], total_budget=10_000, min_cap=1200)
    assert cap == 4650, cap
    s_trim = truncate_utf8_bytes("中" * 2000, 300)
    assert len(s_trim.split("\n")[0].encode("utf-8")) <= 300 and "[A回复过长已截断]" in s_trim, s_trim
    assert RE_SPECIAL_IN_CMD.search("python /home/pj/paper/draft.docx") is not None
    print("✅ 测试 5：UTF-8 水填充配额与跨平台特殊文件路径正则通过")

    print("🎉 自测全部通过")


def build_parser() -> argparse.ArgumentParser:
    """Build single-dash underscore CLI parser per p-code-style."""
    parser = argparse.ArgumentParser(description="Extract lossless session evidence pack for p-learn.")
    parser.add_argument("-cid", default="", help="Antigravity conversation ID(s), comma-separated; defaults to env.")
    parser.add_argument("-transcript", default="", help="Explicit JSONL transcript path for Claude Code / Codex.")
    parser.add_argument("-app_data_dir", default="", help="Antigravity app data dir; defaults to env or ~/.gemini/antigravity.")
    parser.add_argument("-repo", default="", help="Explicit git repository path(s), comma-separated.")
    parser.add_argument("-out", default="", help="Output markdown path; defaults to system temp dir.")
    parser.add_argument("-max_step", type=int, default=-1, help="Optional inclusive step_index upper bound.")
    parser.add_argument("-before_ts", default="", help="Optional ISO-8601 timestamp upper bound for logs and git.")
    parser.add_argument("-max_bytes", type=int, default=DEFAULT_MAX_BYTES, help="Soft output byte budget.")
    parser.add_argument("-self_test", action="store_true", help="Run built-in unit tests and exit.")
    return parser


def main(largv: list[str] | None = None) -> None:
    """Orchestrate check -> prepare -> main for evidence extraction."""
    ### check
    parser = build_parser()
    args = parser.parse_args(largv)
    if args.self_test:
        run_self_test()
        return
    max_bytes = check_positive_int(args.max_bytes, "-max_bytes")
    before_ts = parse_iso_ts(args.before_ts) if args.before_ts else 0.0
    if args.before_ts and before_ts <= 0.0:
        fail(f"无法解析 -before_ts：{args.before_ts}")
    ### check to here

    ### prepare
    s_app = args.app_data_dir or os.environ.get("ANTIGRAVITY_APP_DATA_DIR") or str(Path.home() / ".gemini" / "antigravity")
    path_app_data = Path(s_app).expanduser().resolve()
    lsess: list[dict] = []

    if args.transcript:
        path_tr = Path(args.transcript).expanduser().resolve()
        print(f"▶️ 读取显式 transcript：{path_tr}")
        lsess.append(extract_generic_transcript(path_tr, before_ts=before_ts))
    else:
        s_cid = (
            args.cid
            or os.environ.get("ANTIGRAVITY_ROOT_CONVERSATION_ID")
            or os.environ.get("ANTIGRAVITY_CONVERSATION_ID")
            or ""
        ).strip()
        if not s_cid:
            fail("未检测到 ANTIGRAVITY_CONVERSATION_ID 环境变量，请传入 -cid 或 -transcript。")
        lcid = [c.strip() for c in s_cid.split(",") if c.strip()]
        for cid in lcid:
            print(f"📍 提取 Antigravity 会话：{cid}")
            lsess.append(
                extract_antigravity_session(
                    path_app_data, cid, max_step=args.max_step, before_ts=before_ts
                )
            )

    lpath_hint: list[Path] = []
    if args.repo:
        for s_r in args.repo.split(","):
            if s_r.strip():
                lpath_hint.append(Path(s_r.strip()).expanduser())
    for dict_s in lsess:
        lpath_hint.extend(dict_s["lws_path"])
        for fp in dict_s["ltouched"]:
            path_f = Path(fp)
            if path_f.is_absolute():
                lpath_hint.append(path_f)
    lpath_repo = get_git_roots(lpath_hint)

    ts_min = min((s["ts_min"] for s in lsess if s["ts_min"] > 0), default=0.0)
    ts_max = max((s["ts_max"] for s in lsess if s["ts_max"] > 0), default=0.0)
    if before_ts > 0.0:
        ts_max = min(ts_max, before_ts) if ts_max > 0 else before_ts
    include_uncommitted = args.max_step < 0 and not args.before_ts
    ### prepare to here

    ### main
    lgit = extract_git_evidence(lpath_repo, ts_min, ts_max, include_uncommitted=include_uncommitted)
    ldeja_notes, deja_total = get_existing_deja_notes(before_ts=before_ts)
    md_out = build_evidence_markdown(
        lsess,
        lgit,
        max_bytes=max_bytes,
        max_step=args.max_step,
        s_before_ts=args.before_ts,
        ldeja_notes=ldeja_notes,
        deja_total_count=deja_total,
    )

    if args.out:
        path_out = Path(args.out).expanduser().resolve()
    else:
        tag = lsess[0]["id"][:8]
        path_out = Path(tempfile.gettempdir()) / f"retro_evidence_{tag}.md"
    path_out.parent.mkdir(parents=True, exist_ok=True)
    path_out.write_text(md_out, encoding="utf-8")

    n_turns = sum(len(s["lturn"]) for s in lsess)
    n_side = sum(len(s["lside"]) for s in lsess)
    n_sub = sum(len(s["lsubagent"]) for s in lsess)
    n_cp = sum(len(s["lcheckpoint"]) for s in lsess)
    print("================ 📊 证据抽取完成 ================")
    print(f"📁 输出文件：{path_out} ({len(md_out.encode('utf-8')) / 1024:.1f} KB)")
    print(f"✅ 会话={len(lsess)} | 主轮数={n_turns} | CHECKPOINT={n_cp} | /btw旁路={n_side} | 子代理={n_sub} | Git仓库={len(lgit)}")
    ### main to here


if __name__ == "__main__":
    # test_args = ["-self_test"]
    # test_args = ["-cid", "3d9d9d0e-1cbe-4293-8b6b-e5ca11a671b5", "-max_step", "1606", "-before_ts", "2026-12-19T15:11:00Z"]
    main()
