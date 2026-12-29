#!/usr/bin/env python3
"""Read-only auditor for Windows Antigravity daily-memory-hygiene scheduled runs.

Functions:
    parse_sidecar_events: Extract scheduled and Run Now trigger records from sidecar_data/events/*.json.
    parse_sidecar_runs: Extract scheduled trigger timestamps and conversation IDs from sidecar.log.
    load_sidecar_runs: Merge events/*.json (primary) and sidecar.log (fallback) into deduplicated trigger history.
    resolve_target_run: Select target conversation ID by -conv_id, -date (UTC+8), or latest trigger.
    calc_step_usd: Compute equivalent USD cost for one sanitized step using agy-quota-hub pricing.json.
    summarize_transcript: Split transcript.jsonl by USER_INPUT phases and tally models, tokens, USD, errors, and edits.
    get_subagents_and_window: Query child subagents and recent root sessions from conversation_summaries.db.
    audit_touched_artifacts: Run AutoDream hygiene checks plus JSON/BOM and real-disk notes.jsonl length checks.
    split_subagent_costs: Separate Phase 1 automatic subagent costs from Phase 2+ human-confirmation subagent costs.
    run_audit: Orchestrate read-only audit report printing.
    run_self_test: Assert-based self-check covering escaping, send_message dedupe, phase cost split, and notes checks.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

for _path_lib_dir in (
    Path(__file__).resolve().parents[2] / "p-learn" / "scripts",
    Path.home() / ".gemini" / "config" / "skills" / "p-learn" / "scripts",
    Path(r"F:\core\codex-config\skills-using\root\p-learn\scripts"),
):
    if (_path_lib_dir / "agy_transcript_lib.py").is_file():
        if str(_path_lib_dir) not in sys.path:
            sys.path.insert(0, str(_path_lib_dir))
        break

import agy_transcript_lib as atl  # noqa: E402

TZ_CST = timezone(timedelta(hours=8))
DEJA_HARD_CAP = 260
RE_TRIGGER_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \[schedule\] Triggering command:")
RE_CONVID_LINE = re.compile(r'"conversationId"\s*:\s*"([0-9a-f-]{36})"')

PATH_AGY_ROOT = (Path.home() / ".gemini" / "antigravity").resolve()
PATH_SIDECAR_DIR = (Path.home() / ".gemini" / "config" / "sidecars" / "daily-memory-hygiene").resolve()
PATH_SIDECAR_DATA = PATH_AGY_ROOT / "sidecar_data" / "daily-memory-hygiene"
PATH_QUOTA_HUB = Path(r"F:\core\agy-quota-hub")


def fail(msg: str) -> None:
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def warn(msg: str) -> None:
    print(f"⚠️  {msg}")


def load_external_helpers() -> tuple:
    """Import sync_usage, scan_recent_sessions, and codex_rollout_adapter helpers lazily."""
    for path_dir in (PATH_QUOTA_HUB / "collector", PATH_SIDECAR_DIR):
        s_dir = str(path_dir)
        if path_dir.is_dir() and s_dir not in sys.path:
            sys.path.insert(0, s_dir)
    import scan_recent_sessions as srs  # type: ignore
    import sync_usage  # type: ignore

    try:
        import codex_rollout_adapter as cra  # type: ignore
    except ImportError:
        cra = None

    return sync_usage, srs, cra


def parse_sidecar_events(path_events_dir: Path) -> list[dict]:
    """Parse sidecar_data/events/*.json (covers both scheduled ticks and Run Now; immune to sidecar.log rotation)."""
    if not path_events_dir.is_dir():
        return []
    lrun: list[dict] = []
    for path_ev in sorted(path_events_dir.glob("*.json")):
        try:
            dict_ev = json.loads(path_ev.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            continue
        dict_nc = ((dict_ev.get("payload") or {}).get("newConversation")) or {}
        cid = str(dict_nc.get("conversationId") or "").strip()
        if len(cid) != 36:
            continue
        raw_ms = dict_ev.get("timestampMs")
        ts_epoch = 0.0
        ts_utc = ""
        date_cst = ""
        if raw_ms is not None and str(raw_ms).strip():
            try:
                ts_epoch = int(str(raw_ms).strip()) / 1000.0
                dt_utc = datetime.fromtimestamp(ts_epoch, timezone.utc)
                ts_utc = dt_utc.strftime("%Y-%m-%d %H:%M:%S")
                date_cst = dt_utc.astimezone(TZ_CST).strftime("%Y-%m-%d")
            except (ValueError, OSError):
                pass
        lrun.append(
            {
                "conv_id": cid,
                "trigger_utc": ts_utc,
                "date_cst": date_cst,
                "trigger_ts": ts_epoch,
                "source": "events",
            }
        )
    lrun.sort(key=lambda r: r["trigger_ts"])
    return lrun


def parse_sidecar_runs(path_log: Path) -> list[dict]:
    """Parse sidecar.log into chronological trigger records with UTC/CST timestamps and conversationId."""
    if not path_log.exists():
        return []
    lrun: list[dict] = []
    cur_utc: str | None = None
    for ln in path_log.read_text(encoding="utf-8", errors="replace").splitlines():
        m_trig = RE_TRIGGER_LINE.match(ln)
        if m_trig:
            cur_utc = m_trig.group(1)
            continue
        m_cid = RE_CONVID_LINE.search(ln)
        if m_cid:
            ts_utc = cur_utc or ""
            date_cst = ""
            ts_epoch = 0.0
            if ts_utc:
                try:
                    dt_utc = datetime.strptime(ts_utc, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                    ts_epoch = dt_utc.timestamp()
                    date_cst = dt_utc.astimezone(TZ_CST).strftime("%Y-%m-%d")
                except ValueError:
                    pass
            lrun.append(
                {
                    "conv_id": m_cid.group(1),
                    "trigger_utc": ts_utc,
                    "date_cst": date_cst,
                    "trigger_ts": ts_epoch,
                    "source": "log",
                }
            )
            cur_utc = None
    return lrun


def load_sidecar_runs(path_events_dir: Path, path_log: Path) -> list[dict]:
    """Combine events/*.json (primary) and sidecar.log (fallback), deduplicating by conversationId."""
    dict_by_cid: dict[str, dict] = {}
    for dict_r in parse_sidecar_runs(path_log):
        dict_by_cid[dict_r["conv_id"]] = dict_r
    for dict_r in parse_sidecar_events(path_events_dir):
        dict_by_cid[dict_r["conv_id"]] = dict_r
    lmerged = list(dict_by_cid.values())
    lmerged.sort(key=lambda r: (r["trigger_ts"], r["conv_id"]))
    return lmerged


def resolve_target_run(lrun: list[dict], conv_id: str | None, date_cst: str | None) -> tuple[str, dict | None]:
    """Resolve target conversation ID from CLI override or sidecar events/log history."""
    if conv_id:
        prefix = conv_id.strip().lower()
        for dict_r in reversed(lrun):
            if dict_r["conv_id"].lower().startswith(prefix):
                return dict_r["conv_id"], dict_r
        if len(prefix) == 36:
            return prefix, None
        fail(f"在 events/ 与 sidecar.log 中未匹配到前缀为 {conv_id} 的会话，请传完整 36 位 UUID")
    if date_cst:
        lmatch = [r for r in lrun if r["date_cst"] == date_cst.strip()]
        if not lmatch:
            fail(f"events/ 与 sidecar.log 中未找到北京时间 {date_cst} 的触发记录")
        return lmatch[-1]["conv_id"], lmatch[-1]
    if not lrun:
        fail("events/ 与 sidecar.log 中没有可用触发记录，请使用 -conv_id 指定会话")
    return lrun[-1]["conv_id"], lrun[-1]


def calc_step_usd(dict_step: dict, dict_pricing: dict) -> float:
    """Calculate equivalent USD cost for one sanitized step from pricing.json rules."""
    model = str(dict_step.get("model") or "")
    dict_rule = dict_pricing.get("default") or {"input_per_1m": 3.0, "output_per_1m": 15.0, "cache_read_per_1m": 0.15}
    for r in dict_pricing.get("rules") or []:
        if model.startswith(str(r.get("prefix", ""))):
            dict_rule = r
            break
    n_in = int(dict_step.get("input_tokens") or 0)
    n_cr = int(dict_step.get("cache_read_tokens") or 0)
    n_out = int(dict_step.get("output_tokens") or 0)
    return (
        n_in * float(dict_rule["input_per_1m"])
        + n_cr * float(dict_rule["cache_read_per_1m"])
        + n_out * float(dict_rule["output_per_1m"])
    ) / 1_000_000.0


def _get_tc_arg(
    dict_args: dict,
    lfull_tc: list[dict],
    tc_idx: int,
    expected_name: str,
    arg_key: str,
):
    """Unconditionally prefer unescaped args from transcript_full.jsonl at tc_idx; decode compact fallback otherwise."""
    if tc_idx < len(lfull_tc) and lfull_tc[tc_idx].get("name") == expected_name:
        val_full = (lfull_tc[tc_idx].get("args") or {}).get(arg_key)
        if val_full is not None:
            return val_full
    raw = dict_args.get(arg_key)
    if isinstance(raw, str):
        return atl.decode_compact_arg(raw)
    return raw


def _extract_call_mcp_deja_q(raw_margs) -> str | None:
    """Extract deja remember 'q' text from call_mcp_tool Arguments (dict or JSON string)."""
    if isinstance(raw_margs, dict):
        if "remember" in str(raw_margs.get("mode") or ""):
            return str(raw_margs.get("q") or "").strip()
        return None
    if isinstance(raw_margs, str):
        s_dec = atl.decode_compact_arg(raw_margs)
        try:
            obj = json.loads(s_dec)
            if isinstance(obj, dict) and "remember" in str(obj.get("mode") or ""):
                return str(obj.get("q") or "").strip()
        except ValueError:
            pass
        if "remember" in s_dec:
            return s_dec
    return None


def summarize_transcript(path_brain: Path, cid: str, dict_pricing: dict, extract_step_fn) -> dict:
    """Parse transcript.jsonl (+ transcript_full.jsonl by exact tc_idx) into phases, costs, errors, and writes."""
    path_t = path_brain / cid / ".system_generated" / "logs" / "transcript.jsonl"
    path_f = path_brain / cid / ".system_generated" / "logs" / "transcript_full.jsonl"
    if not path_t.exists():
        fail(f"找不到会话日志：{path_t}")
    lline = path_t.read_text(encoding="utf-8", errors="replace").splitlines()
    has_full = path_f.exists()
    lfull = path_f.read_text(encoding="utf-8", errors="replace").splitlines() if has_full else []

    phase = 0
    dict_phases: dict[int, dict] = {}
    lerror: list[dict] = []
    lpath_edited: list[str] = []
    lremember: list[str] = []
    lremember_over: list[tuple[int, str]] = []
    lsend_msg: list[str] = []
    lpending_ops: list[tuple[str, str]] = []
    expect_deja_cli = False

    def _ensure_phase(p_idx: int) -> dict:
        return dict_phases.setdefault(
            p_idx,
            {
                "phase": p_idx,
                "user_text": "",
                "t_start": "",
                "t_end": "",
                "turns": 0,
                "dict_models": {},
                "in_tokens": 0,
                "cr_tokens": 0,
                "out_tokens": 0,
                "usd": 0.0,
            },
        )

    def _commit_op(kind: str, val: str) -> None:
        if kind == "edit":
            if val and val not in lpath_edited:
                lpath_edited.append(val)
        elif kind == "remember":
            if val:
                lremember.append(val[:160])
                if len(val) > DEJA_HARD_CAP:
                    lremember_over.append((len(val), val[:90]))

    def _flush_pending() -> None:
        while lpending_ops:
            kind, val = lpending_ops.pop(0)
            _commit_op(kind, val)

    for idx, raw_ln in enumerate(lline, 1):
        if not raw_ln.strip():
            continue
        dict_rec = json.loads(raw_ln)
        step_type = str(dict_rec.get("type") or "")
        ts = str(dict_rec.get("created_at") or "")
        dict_frec = json.loads(lfull[idx - 1]) if (has_full and idx <= len(lfull)) else None

        if step_type == "USER_INPUT":
            _flush_pending()
            expect_deja_cli = False
            phase += 1
            dict_p = _ensure_phase(phase)
            raw_full = dict_frec.get("content") if dict_frec is not None else dict_rec.get("content")
            m_req = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", str(raw_full or ""), re.S)
            u_txt = (m_req.group(1) if m_req else str(raw_full or "")).strip()
            dict_p["user_text"] = re.sub(r"\s+", " ", u_txt)[:140]
            if not dict_p["t_start"]:
                dict_p["t_start"] = ts
            dict_p["t_end"] = ts
            continue

        if dict_rec.get("error"):
            lerror.append({"phase": phase, "line": idx, "ts": ts, "error": str(dict_rec.get("error"))[:220]})

        if step_type == "GENERIC":
            is_failed = bool(dict_rec.get("error")) or dict_rec.get("status") == "ERROR"
            if lpending_ops:
                kind, val = lpending_ops.pop(0)
                if not is_failed:
                    _commit_op(kind, val)
            if expect_deja_cli and dict_rec.get("exit_code") == 0:
                raw_cli = dict_frec.get("content") if dict_frec is not None else dict_rec.get("content")
                for hit in re.findall(r"deja:\s*remembered[^\r\n]*", str(raw_cli or "")):
                    lremember.append(f"[CLI] {hit.strip()}"[:160])
            continue

        if step_type == "PLANNER_RESPONSE":
            _flush_pending()
            expect_deja_cli = False
            dict_step = extract_step_fn(dict_rec, "app", cid)
            if dict_step:
                dict_p = _ensure_phase(phase)
                if not dict_p["t_start"]:
                    dict_p["t_start"] = ts
                dict_p["t_end"] = ts
                dict_p["turns"] += 1
                m_name = str(dict_step.get("model") or "unknown")
                dict_p["dict_models"][m_name] = dict_p["dict_models"].get(m_name, 0) + 1
                dict_p["in_tokens"] += int(dict_step.get("input_tokens") or 0)
                dict_p["cr_tokens"] += int(dict_step.get("cache_read_tokens") or 0)
                dict_p["out_tokens"] += int(dict_step.get("output_tokens") or 0)
                dict_p["usd"] += calc_step_usd(dict_step, dict_pricing)
            lfull_tc = (dict_frec.get("tool_calls") or []) if dict_frec is not None else []
            for tc_idx, tc in enumerate(dict_rec.get("tool_calls") or []):
                name = str(tc.get("name") or "")
                dict_args = tc.get("args") or {}
                if name in ("edit_file", "write_file"):
                    target = str(_get_tc_arg(dict_args, lfull_tc, tc_idx, name, "Path") or "").strip()
                    lpending_ops.append(("edit", target))
                elif name == "mcp_deja_deja" and "remember" in str(dict_args.get("mode") or ""):
                    s_q = str(_get_tc_arg(dict_args, lfull_tc, tc_idx, name, "q") or "").strip()
                    lpending_ops.append(("remember", s_q))
                elif name == "call_mcp_tool" and "deja" in str(dict_args.get("ServerName") or "").lower():
                    raw_margs = _get_tc_arg(dict_args, lfull_tc, tc_idx, name, "Arguments")
                    s_q = _extract_call_mcp_deja_q(raw_margs)
                    lpending_ops.append(("remember", s_q or ""))
                elif name == "run_command":
                    cmd_str = str(_get_tc_arg(dict_args, lfull_tc, tc_idx, name, "CommandLine") or "")
                    if re.search(r"\bdeja(?:\.exe)?\b", cmd_str, re.I) and re.search(r"\bremember\b", cmd_str, re.I):
                        expect_deja_cli = True
                    lpending_ops.append(("other", ""))
                elif name == "send_message":
                    msg = str(_get_tc_arg(dict_args, lfull_tc, tc_idx, name, "Message") or "").strip()
                    if msg:
                        lsend_msg.append(msg)
                    lpending_ops.append(("other", ""))
                else:
                    lpending_ops.append(("other", ""))
    _flush_pending()

    lphase = [dict_phases[k] for k in sorted(dict_phases)]
    return {
        "cid": cid,
        "lphase": lphase,
        "total_turns": sum(p["turns"] for p in lphase),
        "total_usd": sum(p["usd"] for p in lphase),
        "lerror": lerror,
        "lpath_edited": lpath_edited,
        "lremember": lremember,
        "lremember_over": lremember_over,
        "lsend_msg": lsend_msg,
    }


def get_subagents_and_window(path_db: Path, cid: str, trigger_ts: float) -> tuple[list[dict], list[dict]]:
    """Query direct child subagents of cid and nearby sessions in [trigger-24h, trigger+15m]."""
    if not path_db.exists():
        fail(f"找不到会话数据库：{path_db}")
    con = sqlite3.connect(f"file:{path_db}?mode=ro", uri=True)
    try:
        cur = con.cursor()
        lsub = [
            {"id": r[0], "agent_name": r[1] or "subagent", "steps": int(r[2] or 0), "mtime": str(r[3] or "")}
            for r in cur.execute(
                """
                SELECT conversation_id, agent_name, step_count, last_modified_time
                FROM conversation_summaries
                WHERE parent_conversation_id = ?
                ORDER BY last_modified_time ASC
                """,
                (cid,),
            ).fetchall()
        ]
        lwin: list[dict] = []
        if trigger_ts > 0:
            s_lo = datetime.fromtimestamp(trigger_ts - 24 * 3600, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            s_hi = datetime.fromtimestamp(trigger_ts + 900, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            for r in cur.execute(
                """
                SELECT conversation_id, title, step_count, agent_name, parent_conversation_id, last_modified_time
                FROM conversation_summaries
                WHERE last_modified_time >= ? AND last_modified_time <= ?
                ORDER BY last_modified_time DESC
                """,
                (s_lo, s_hi),
            ).fetchall():
                lwin.append(
                    {
                        "id": r[0],
                        "title": (r[1] or "").strip(),
                        "steps": int(r[2] or 0),
                        "agent_name": (r[3] or "").strip(),
                        "parent_id": (r[4] or "").strip(),
                        "mtime": str(r[5] or "")[:19],
                    }
                )
    finally:
        con.close()
    return lsub, lwin


def split_subagent_costs(dict_main: dict, lsub_sum: list[dict]) -> tuple[float, float]:
    """Split subagent USD into Phase 1 (automatic) vs Phase 2+ (manual follow-up) by start timestamp."""
    lphase = dict_main.get("lphase") or []
    phase2_start_ts = atl.parse_iso_ts(lphase[1]["t_start"]) if len(lphase) >= 2 else 0.0
    sub_p1 = 0.0
    sub_later = 0.0
    for dict_s in lsub_sum:
        slp = dict_s.get("lphase") or []
        sub_ts = atl.parse_iso_ts(slp[0]["t_start"]) if slp and slp[0].get("t_start") else atl.parse_iso_ts(str(dict_s.get("mtime") or ""))
        if phase2_start_ts > 0.0 and sub_ts >= phase2_start_ts - 1.0:
            sub_later += float(dict_s["total_usd"])
        else:
            sub_p1 += float(dict_s["total_usd"])
    return sub_p1, sub_later


def audit_touched_artifacts(
    lpath_edited: list[str],
    path_notes: Path,
    path_sidecar: Path,
    check_rule_fn,
    win_start_ts: float = 0.0,
    win_end_ts: float = 0.0,
) -> dict:
    """Run AutoDream checks on edited .agents/rules/*.md plus JSON/BOM and real-disk notes.jsonl length checks."""
    lrule_res: list[dict] = []
    for raw_p in lpath_edited:
        path_f = Path(raw_p)
        if ".agents" in path_f.parts and "rules" in path_f.parts and path_f.suffix == ".md":
            if not path_f.exists():
                lrule_res.append({"path": str(path_f), "exists": False})
                continue
            has_bom = path_f.read_bytes().startswith(b"\xef\xbb\xbf")
            dict_res = check_rule_fn(path_f)
            lrule_res.append({"path": str(path_f), "exists": True, "bom": has_bom, "audit": dict_res})

    dict_notes = {"exists": path_notes.exists(), "lines": 0, "bom": False, "lbad": [], "lsession_over": [], "session_count": 0}
    if path_notes.exists():
        raw_n = path_notes.read_bytes()
        dict_notes["bom"] = raw_n.startswith(b"\xef\xbb\xbf")
        lln = raw_n.decode("utf-8", errors="replace").splitlines()
        dict_notes["lines"] = len(lln)
        for i, ln in enumerate(lln, 1):
            try:
                dict_obj = json.loads(ln)
            except json.JSONDecodeError as exc:
                dict_notes["lbad"].append(f"L{i}:{exc}")
                continue
            if win_start_ts > 0.0 and win_end_ts > 0.0:
                ts_n = atl.parse_iso_ts(str(dict_obj.get("ts") or ""))
                if (win_start_ts - 5.0) <= ts_n <= (win_end_ts + 120.0):
                    dict_notes["session_count"] += 1
                    s_txt = str(dict_obj.get("text") or "").strip()
                    if len(s_txt) > DEJA_HARD_CAP:
                        dict_notes["lsession_over"].append((i, len(s_txt), s_txt[:90]))

    dict_sc = {"exists": path_sidecar.exists(), "bom": False, "valid": False, "grants": 0}
    if path_sidecar.exists():
        raw_s = path_sidecar.read_bytes()
        dict_sc["bom"] = raw_s.startswith(b"\xef\xbb\xbf")
        try:
            dict_sdata = json.loads(raw_s.decode("utf-8"))
            dict_sc["valid"] = True
            dict_sc["grants"] = len((dict_sdata.get("agent_permissions") or {}).get("access_grants") or [])
        except json.JSONDecodeError:
            dict_sc["valid"] = False
    return {"lrule_res": lrule_res, "notes": dict_notes, "sidecar": dict_sc}


def run_audit(conv_id: str | None, date_cst: str | None, show_review: bool) -> int:
    ### check
    path_events = PATH_SIDECAR_DATA / "events"
    path_log = PATH_SIDECAR_DATA / "logs" / "sidecar.log"
    path_db = PATH_AGY_ROOT / "conversation_summaries.db"
    path_brain = PATH_AGY_ROOT / "brain"
    path_pricing = PATH_QUOTA_HUB / "server" / "pricing.json"
    path_sidecar = PATH_SIDECAR_DIR / "sidecar.json"
    if not path_pricing.exists():
        fail(f"找不到费率文件：{path_pricing}")
    ### to here

    ### prepare
    sync_usage, srs, cra = load_external_helpers()
    dict_pricing = json.loads(path_pricing.read_text(encoding="utf-8"))
    lrun = load_sidecar_runs(path_events, path_log)
    target_cid, dict_run = resolve_target_run(lrun, conv_id, date_cst)
    dict_main = summarize_transcript(path_brain, target_cid, dict_pricing, sync_usage.extract_sanitized_step)
    trigger_ts = dict_run["trigger_ts"] if dict_run else 0.0
    lsub_meta, lwin = get_subagents_and_window(path_db, target_cid, trigger_ts)
    dict_codex_win = (
        cra.get_codex_window_and_health(
            cra.get_codex_root(),
            trigger_ts,
            PATH_SIDECAR_DATA / "data" / "state.json",
            PATH_SIDECAR_DATA,
            path_sidecar,
        )
        if cra is not None
        else None
    )
    lsub_sum = [
        {**meta, **summarize_transcript(path_brain, meta["id"], dict_pricing, sync_usage.extract_sanitized_step)}
        for meta in lsub_meta
    ]
    lphase = dict_main["lphase"]
    win_start_ts = atl.parse_iso_ts(lphase[0]["t_start"]) if lphase else 0.0
    win_end_ts = atl.parse_iso_ts(lphase[-1]["t_end"]) if lphase else 0.0
    dict_art = audit_touched_artifacts(
        dict_main["lpath_edited"],
        srs.get_notes_path(),
        path_sidecar,
        srs.check_rule_hygiene,
        win_start_ts=win_start_ts,
        win_end_ts=win_end_ts,
    )
    ### to here

    ### main
    print("================ 📊 Daily Memory Hygiene 只读审计报告")
    trig_str = f"{dict_run['trigger_utc']} UTC (CST {dict_run['date_cst']})" if dict_run else "(手动指定)"
    print(f"📍 目标会话 : {target_cid} | 触发: {trig_str}")

    first_phase_usd = lphase[0]["usd"] if lphase else 0.0
    sub_p1_usd, sub_later_usd = split_subagent_costs(dict_main, lsub_sum)
    sub_total_usd = sub_p1_usd + sub_later_usd
    print("\n--- 1. 主会话分阶段（首轮 08:00 定时 / Run Now 巡检 vs 后续人工确认轮） ---")
    for dict_p in lphase:
        print(
            f"  Phase {dict_p['phase']} ({dict_p['t_start']} .. {dict_p['t_end']}): "
            f"turns={dict_p['turns']}, models={dict_p['dict_models']}, "
            f"in={dict_p['in_tokens']:,}, cr={dict_p['cr_tokens']:,}, out={dict_p['out_tokens']:,}, "
            f"usd=${dict_p['usd']:.4f}"
        )
        if dict_p["user_text"]:
            print(f"    U: {dict_p['user_text']}")

    print(f"\n--- 2. 附挂子代理（{len(lsub_sum)} 个） ---")
    for dict_s in lsub_sum:
        models_all: dict[str, int] = {}
        for dict_p in dict_s["lphase"]:
            for k, v in dict_p["dict_models"].items():
                models_all[k] = models_all.get(k, 0) + v
        print(
            f"  {dict_s['id'][:8]} ({dict_s['agent_name']}, steps={dict_s['steps']}): "
            f"turns={dict_s['total_turns']}, models={models_all}, "
            f"usd=${dict_s['total_usd']:.4f}, errors={len(dict_s['lerror'])}"
        )
        for idx_m, msg in enumerate(dict_s["lsend_msg"], 1):
            preview = msg if show_review else (msg[:600] + ("..." if len(msg) > 600 else ""))
            print(f"    [send_message #{idx_m} ({len(msg)} chars)]\n{preview}")

    later_sub_part = f"（含后续轮子代理 ${sub_later_usd:.4f}）" if sub_later_usd > 0 else ""
    print(
        f"\n💰 费用汇总 : 首轮自动巡检 = ${first_phase_usd + sub_p1_usd:.4f} "
        f"(主首轮 ${first_phase_usd:.4f} + 首轮子代理 ${sub_p1_usd:.4f}) | "
        f"全会话累计 = ${dict_main['total_usd'] + sub_total_usd:.4f}{later_sub_part}"
    )

    print(f"\n--- 3. 报错统计（主 {len(dict_main['lerror'])} / 子 {sum(len(s['lerror']) for s in lsub_sum)}） ---")
    if not dict_main["lerror"] and all(not s["lerror"] for s in lsub_sum):
        print("  ✅ 零报错")
    for dict_e in dict_main["lerror"]:
        print(f"  ⚠️  MAIN P{dict_e['phase']} L{dict_e['line']} {dict_e['ts']}: {dict_e['error']}")
    for dict_s in lsub_sum:
        for dict_e in dict_s["lerror"]:
            print(f"  ⚠️  SUB {dict_s['id'][:8]} L{dict_e['line']} {dict_e['ts']}: {dict_e['error']}")

    print(f"\n--- 4. 改动文件与实盘完整性（编辑 {len(dict_main['lpath_edited'])} 文件 / deja remember {len(dict_main['lremember'])} 条） ---")
    for raw_p in dict_main["lpath_edited"]:
        print(f"  📝 {raw_p}")
    for dict_r in dict_art["lrule_res"]:
        if not dict_r["exists"]:
            print(f"  ❌ 缺失规则文件：{dict_r['path']}")
            continue
        dict_au = dict_r["audit"]
        ok = (
            (not dict_r["bom"])
            and (not dict_au["over_limit"])
            and (not dict_au.get("over_bytes"))
            and (not dict_au["lrel_hit"])
            and (not dict_au["lmissing"])
        )
        icon = "✅" if ok else "⚠️ "
        kb_str = f"/{dict_au['byte_size'] / 1024.0:.1f}KB" if "byte_size" in dict_au else ""
        print(
            f"  {icon} AutoDream {Path(dict_r['path']).name}: "
            f"{dict_au['line_count']}行{kb_str}, over_bytes={dict_au.get('over_bytes', False)}, bom={dict_r['bom']}, rel={dict_au['lrel_hit']}, missing={dict_au['lmissing']}"
        )
    dict_n = dict_art["notes"]
    dict_sc = dict_art["sidecar"]
    print(f"  {'✅' if dict_n['exists'] and not dict_n['bom'] and not dict_n['lbad'] else '❌'} notes.jsonl: lines={dict_n['lines']}, bom={dict_n['bom']}, bad={dict_n['lbad']}")
    if dict_n["lsession_over"]:
        for lno, n_len, s_prev in dict_n["lsession_over"]:
            print(f"  ⚠️  实盘 notes.jsonl L{lno} 超 {DEJA_HARD_CAP} 字硬上限 ({n_len} 字): {s_prev}...")
    elif dict_main.get("lremember_over"):
        for n_len, s_prev in dict_main["lremember_over"]:
            print(f"  ⚠️  deja 写入超 {DEJA_HARD_CAP} 字硬上限 ({n_len} 字): {s_prev}...")
    elif dict_main["lremember"] or dict_n["session_count"]:
        print(f"  ✅ 本轮写入的 deja 笔记实盘字数均 <= {DEJA_HARD_CAP} 字")
    print(f"  {'✅' if dict_sc['valid'] and not dict_sc['bom'] else '❌'} sidecar.json: valid={dict_sc['valid']}, bom={dict_sc['bom']}, grants={dict_sc['grants']}")

    print(f"\n--- 5. 触发窗口周边会话（前24h ~ 后15m，供漏扫与竞态核对） ---")
    print(f"  [5.1 agy 窗口会话（共 {len(lwin)} 条）]")
    for dict_w in lwin:
        tag = f"sub({dict_w['agent_name']})->{dict_w['parent_id'][:8]}" if dict_w["parent_id"] else "root"
        print(f"  {dict_w['id'][:8]} | {tag:22s} | st={dict_w['steps']:3d} | {dict_w['mtime']} | {dict_w['title'][:42]}")
    if dict_codex_win is not None:
        print(
            f"\n  [5.2 Codex 窗口会话与健康核对（root={dict_codex_win['n_root']}, sub={dict_codex_win['n_sub']}, "
            f"zst={dict_codex_win['n_zst']}, 入批={dict_codex_win['n_in_batch']}, 延后={dict_codex_win['n_deferred']}, "
            f"bad_lines={dict_codex_win['n_bad_lines']}, zstd={dict_codex_win['zstd_backend']}, "
            f"sessions_grant={dict_codex_win['has_sessions_grant']}）]"
        )
        for dict_c in dict_codex_win["lentry"]:
            tag_c = f"sub({dict_c['agent_name'][:14]})->{dict_c['parent_id'][:8]}" if dict_c["is_subagent"] else "root"
            fmt_c = "zst" if dict_c["is_compressed"] else "jsonl"
            ts_c = datetime.fromtimestamp(dict_c["last_ts"], TZ_CST).strftime("%Y-%m-%d %H:%M CST")
            print(
                f"  {dict_c['id'][:8]} | {tag_c:26s} | {fmt_c:5s} | st={dict_c['steps']:3d} | {ts_c} | "
                f"{dict_c['status']:10s} | {Path(dict_c['ws']).name if dict_c['ws'] != '(无工作区)' else dict_c['ws']} | {dict_c['title'][:32]}"
            )
        if not dict_codex_win["lwarn"]:
            print("  ✅ Codex 窗口核对无告警")
        else:
            for s_w in dict_codex_win["lwarn"]:
                print(f"  ⚠️  {s_w}")
    ### to here
    return 0


def run_self_test() -> int:
    """Assert-based self-check covering escaping immunity, send_message dedupe, phase cost split, and notes checks."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        path_tmp = Path(tmp_dir)
        path_log = path_tmp / "sidecar.log"
        path_log.write_text(
            "\n".join(
                [
                    '2026-12-07 12:00:17 [schedule] Triggering command: "agentapi" [new-conversation]',
                    '      "conversationId": "11111111-1111-1111-1111-111111111111"',
                    '2026-12-08 12:00:17 [schedule] Triggering command: "agentapi" [new-conversation]',
                    '      "conversationId": "22222222-2222-2222-2222-222222222222"',
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        lrun = parse_sidecar_runs(path_log)
        assert len(lrun) == 2 and lrun[1]["date_cst"] == "2026-12-08", lrun
        path_events_tmp = path_tmp / "events"
        path_events_tmp.mkdir(parents=True, exist_ok=True)
        ts_ms_ev = int(datetime(2026, 12, 9, 0, 5, 0, tzinfo=timezone.utc).timestamp() * 1000)
        (path_events_tmp / "20261209_080500_33333333.json").write_text(
            json.dumps(
                {
                    "timestampMs": str(ts_ms_ev),
                    "error": "",
                    "payload": {"newConversation": {"conversationId": "33333333-3333-3333-3333-333333333333"}},
                }
            ),
            encoding="utf-8",
        )
        lmerged = load_sidecar_runs(path_events_tmp, path_log)
        assert len(lmerged) == 3 and lmerged[-1]["date_cst"] == "2026-12-09" and lmerged[-1]["source"] == "events", lmerged
        cid_latest, _ = resolve_target_run(lmerged, None, None)
        assert cid_latest == "33333333-3333-3333-3333-333333333333"
        cid_by_date, _ = resolve_target_run(lmerged, None, "2026-12-07")
        assert cid_by_date == "11111111-1111-1111-1111-111111111111"

        dict_pricing = {
            "rules": [{"prefix": "gemini-4-neon", "input_per_1m": 3.0, "output_per_1m": 15.0, "cache_read_per_1m": 0.15}],
            "default": {"input_per_1m": 3.0, "output_per_1m": 15.0, "cache_read_per_1m": 0.15},
        }
        usd = calc_step_usd({"model": "gemini-4-neon-xhigh", "input_tokens": 100_000, "cache_read_tokens": 1_000_000, "output_tokens": 10_000}, dict_pricing)
        assert abs(usd - (0.30 + 0.15 + 0.15)) < 1e-9, usd

        # Verify: 255-char Windows path note (265 escaped in compact transcript.jsonl) MUST NOT false-flag > 260;
        # 270-char note MUST flag; 2 parallel send_message calls MUST emit 2 entries (not 4); failed edit_file is dropped.
        cid = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        path_logs = path_tmp / cid / ".system_generated" / "logs"
        path_logs.mkdir(parents=True, exist_ok=True)
        q_ok_real = (r"F:\a\b\c\d\e\f\g\h\i\j" + "字" * (255 - 22))
        assert len(q_ok_real) == 255 and len(json.dumps(q_ok_real)) > 265
        q_over_real = "超" * 270
        lrec_compact = [
            {"type": "USER_INPUT", "created_at": "2026-12-08T12:00:17Z", "content": "<USER_REQUEST>run</USER_REQUEST>"},
            {
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-12-08T12:00:18Z",
                "model": "gemini-4-neon-xhigh",
                "input_tokens": 100_000,
                "cache_read_tokens": 0,
                "output_tokens": 10_000,
                "tool_calls": [
                    {"name": "edit_file", "args": {"Path": json.dumps(r"F:\demo\.agents\rules\ok.md")}},
                    {"name": "edit_file", "args": {"Path": json.dumps(r"F:\demo\.agents\rules\denied.md")}},
                    {"name": "mcp_deja_deja", "args": {"mode": '"remember"', "q": json.dumps(q_ok_real)}},
                    {"name": "mcp_deja_deja", "args": {"mode": '"remember"', "q": json.dumps(q_over_real)}},
                    {"name": "send_message", "args": {"Message": '"m1"'}},
                    {"name": "send_message", "args": {"Message": '"m2"'}},
                ],
            },
            {"type": "GENERIC", "created_at": "2026-12-08T12:00:18Z", "status": "DONE", "content": "ok"},
            {"type": "GENERIC", "created_at": "2026-12-08T12:00:18Z", "status": "ERROR", "error": "hook deny"},
            {"type": "GENERIC", "created_at": "2026-12-08T12:00:18Z", "status": "DONE", "content": "ok"},
            {"type": "GENERIC", "created_at": "2026-12-08T12:00:18Z", "status": "DONE", "content": "ok"},
            {"type": "GENERIC", "created_at": "2026-12-08T12:00:18Z", "status": "DONE", "content": "ok"},
            {"type": "GENERIC", "created_at": "2026-12-08T12:00:18Z", "status": "DONE", "content": "ok"},
            {"type": "USER_INPUT", "created_at": "2026-12-09T07:55:00Z", "content": "<USER_REQUEST>确认执行</USER_REQUEST>"},
            {
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-12-09T07:55:05Z",
                "model": "gemini-4-neon-xhigh",
                "input_tokens": 50_000,
                "cache_read_tokens": 200_000,
                "output_tokens": 5_000,
                "tool_calls": [{"name": "run_command", "args": {"CommandLine": '"python batch deja remember"'}}],
            },
            {
                "type": "GENERIC",
                "created_at": "2026-12-09T07:55:06Z",
                "exit_code": 0,
                "content": "Command output:\ndeja: remembered under scratch/sys_ops — ok\n",
            },
        ]
        lrec_full = list(lrec_compact)
        lrec_full[1] = {
            **lrec_compact[1],
            "tool_calls": [
                {"name": "edit_file", "args": {"Path": r"F:\demo\.agents\rules\ok.md"}},
                {"name": "edit_file", "args": {"Path": r"F:\demo\.agents\rules\denied.md"}},
                {"name": "mcp_deja_deja", "args": {"mode": "remember", "q": q_ok_real}},
                {"name": "mcp_deja_deja", "args": {"mode": "remember", "q": q_over_real}},
                {"name": "send_message", "args": {"Message": "full_msg_1"}},
                {"name": "send_message", "args": {"Message": "full_msg_2"}},
            ],
        }
        (path_logs / "transcript.jsonl").write_text("\n".join(json.dumps(r) for r in lrec_compact) + "\n", encoding="utf-8")
        (path_logs / "transcript_full.jsonl").write_text("\n".join(json.dumps(r) for r in lrec_full) + "\n", encoding="utf-8")

        def _fake_extract(rec, _kind, _cid):
            return {
                "model": rec["model"],
                "input_tokens": rec["input_tokens"],
                "cache_read_tokens": rec["cache_read_tokens"],
                "output_tokens": rec["output_tokens"],
            }

        dict_sum = summarize_transcript(path_tmp, cid, dict_pricing, _fake_extract)
        assert dict_sum["lpath_edited"] == [r"F:\demo\.agents\rules\ok.md"], dict_sum["lpath_edited"]
        assert dict_sum["lsend_msg"] == ["full_msg_1", "full_msg_2"], dict_sum["lsend_msg"]
        assert len(dict_sum["lremember_over"]) == 1 and dict_sum["lremember_over"][0][0] == 270, dict_sum["lremember_over"]

        # Verify Phase 1 vs Phase 2 subagent cost split and real-disk notes.jsonl window check.
        p1_usd, p2_usd = split_subagent_costs(
            dict_sum,
            [
                {"total_usd": 1.25, "lphase": [{"t_start": "2026-12-08T12:00:20Z"}]},
                {"total_usd": 0.75, "lphase": [{"t_start": "2026-12-09T07:55:10Z"}]},
            ],
        )
        assert abs(p1_usd - 1.25) < 1e-9 and abs(p2_usd - 0.75) < 1e-9, (p1_usd, p2_usd)

        path_notes_sim = path_tmp / "notes.jsonl"
        path_notes_sim.write_text(
            json.dumps({"ts": "2026-12-09T07:55:06Z", "project": "scratch/sys_ops", "text": "长" * 275}) + "\n",
            encoding="utf-8",
        )
        dict_art = audit_touched_artifacts(
            [],
            path_notes_sim,
            path_tmp / "missing_sidecar.json",
            lambda _p: {},
            win_start_ts=atl.parse_iso_ts("2026-12-08T12:00:17Z"),
            win_end_ts=atl.parse_iso_ts("2026-12-09T07:55:06Z"),
        )
        assert len(dict_art["notes"]["lsession_over"]) == 1 and dict_art["notes"]["lsession_over"][0][1] == 275, dict_art["notes"]

        # Verify Section 5.2 Codex window & health audit (frozen st_mtime, .jsonl.zst, fork double session_meta, missing grant).
        if PATH_SIDECAR_DIR.is_dir() and str(PATH_SIDECAR_DIR) not in sys.path:
            sys.path.insert(0, str(PATH_SIDECAR_DIR))
        try:
            import codex_rollout_adapter as cra  # type: ignore
        except ImportError:
            cra = None
        if cra is not None:
            path_cdx_tmp = path_tmp / "codex_audit_sim"
            path_cday = path_cdx_tmp / "sessions" / "2026" / "12" / "27"
            path_cday.mkdir(parents=True, exist_ok=True)
            cid_ok = "01a21111-0000-7000-8000-000000000001"
            cid_sub = "01a21111-0000-7000-8000-000000000002"
            path_f_ok = path_cday / f"rollout-2026-12-27T01-00-00-{cid_ok}.jsonl"
            path_f_ok.write_text(
                "\n".join(
                    [
                        json.dumps({"timestamp": "2026-12-27T01:00:00Z", "type": "session_meta", "payload": {"id": cid_ok, "cwd": r"F:\demo", "source": "vscode"}}),
                        json.dumps({"timestamp": "2026-12-27T01:00:01Z", "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "UserMessage", "content": [{"type": "text", "text": "a\u2028b"}]}}}),
                        json.dumps({"timestamp": "2026-12-27T01:00:02Z", "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "CommandExecution", "command": ["echo", "1"]}}}),
                        json.dumps({"timestamp": "2026-12-27T01:00:03Z", "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "CommandExecution", "command": ["echo", "2"]}}}),
                        json.dumps({"timestamp": "2026-12-27T01:00:04Z", "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "CommandExecution", "command": ["echo", "3"]}}}),
                        json.dumps({"timestamp": "2026-12-27T01:00:05Z", "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "CommandExecution", "command": ["echo", "4"]}}}),
                        json.dumps({"timestamp": "2026-12-27T18:00:00Z", "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "AgentMessage", "phase": "final_answer", "content": [{"type": "Text", "text": "done"}]}}}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            t_frz = atl.parse_iso_ts("2026-12-27T01:00:00Z")
            import os
            os.utime(path_f_ok, (t_frz, t_frz))
            path_f_sub = path_cday / f"rollout-2026-12-27T18-01-00-{cid_sub}.jsonl"
            path_f_sub.write_text(
                "\n".join(
                    [
                        json.dumps({"timestamp": "2026-12-27T18:01:00Z", "type": "session_meta", "payload": {"id": cid_sub, "session_id": cid_ok, "cwd": r"F:\demo", "source": {"subagent": {"thread_spawn": {"parent_thread_id": cid_ok, "agent_nickname": "Euclid"}}}}}),
                        json.dumps({"timestamp": "2026-12-27T01:00:00Z", "type": "session_meta", "payload": {"id": cid_ok, "cwd": r"F:\demo", "source": "vscode"}}),
                        json.dumps({"timestamp": "2026-12-27T18:02:00Z", "type": "event_msg", "payload": {"type": "item_completed", "thread_id": cid_sub, "item": {"type": "AgentMessage", "phase": "final_answer", "content": [{"type": "Text", "text": "sub ok"}]}}}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            t_sub = atl.parse_iso_ts("2026-12-27T18:02:00Z")
            os.utime(path_f_sub, (t_sub, t_sub))
            zstd_ok, _ = cra.check_zstd_available()
            n_expect_root = 1
            if zstd_ok and cra._zstd_mod is not None and hasattr(cra._zstd_mod, "compress"):
                cid_z = "01a21111-0000-7000-8000-000000000003"
                lz_lines = [
                    json.dumps({"timestamp": "2026-12-27T12:00:00Z", "type": "session_meta", "payload": {"id": cid_z, "cwd": r"F:\demo", "source": "vscode"}}),
                    json.dumps({"timestamp": "2026-12-27T12:00:01Z", "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "UserMessage", "content": [{"type": "text", "text": "zst test"}]}}}),
                    json.dumps({"timestamp": "2026-12-27T12:00:02Z", "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "AgentMessage", "phase": "final_answer", "content": [{"type": "Text", "text": "ok"}]}}}),
                ]
                (path_cday / f"rollout-2026-12-27T12-00-00-{cid_z}.jsonl.zst").write_bytes(
                    cra._zstd_mod.compress(("\n".join(lz_lines) + "\n").encode("utf-8"))
                )
                n_expect_root = 2
            path_sc_sim = path_tmp / "sidecar_sim.json"
            path_sc_sim.write_text(json.dumps({"agent_permissions": {"access_grants": []}}), encoding="utf-8")
            path_st_sim = path_tmp / "state_sim.json"
            path_st_sim.write_text(json.dumps({"processed": {}, "deferred_ids": {}}), encoding="utf-8")
            dict_cw = cra.get_codex_window_and_health(
                path_cdx_tmp,
                atl.parse_iso_ts("2026-12-28T00:00:00Z"),
                path_st_sim,
                path_tmp / "sd_data_sim",
                path_sc_sim,
            )
            assert dict_cw["n_root"] == n_expect_root and dict_cw["n_sub"] == 1 and dict_cw["n_bad_lines"] == 0, dict_cw
            if n_expect_root == 2:
                assert dict_cw["n_zst"] == 1, dict_cw
            assert any("未入批" in w for w in dict_cw["lwarn"]) and any("sidecar.json" in w for w in dict_cw["lwarn"]), dict_cw["lwarn"]
            assert any(e["status"] == "⚠️疑似漏扫" for e in dict_cw["lentry"]), dict_cw["lentry"]

    print("✅ audit_hygiene_run 自检全部通过")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser(description="只读审计 Windows Antigravity daily-memory-hygiene 定时任务执行质量与开销")
    parser.add_argument("-conv_id", type=str, default=None, help="指定定时任务会话 ID（支持前缀）")
    parser.add_argument("-date", type=str, default=None, help="按北京时间触发日期定位（YYYY-MM-DD）")
    parser.add_argument("-show_review", action="store_true", help="输出审阅子代理完整 send_message 正文")
    parser.add_argument("-self_test", action="store_true", help="运行内置断言自检")
    args = parser.parse_args()
    if args.self_test:
        raise SystemExit(run_self_test())
    raise SystemExit(run_audit(args.conv_id, args.date, args.show_review))

# --- Manual test_args presets ---
# test_args_latest = []
# test_args_date = ["-date", "2026-12-08"]
# test_args_self = ["-self_test"]
