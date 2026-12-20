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
    audit_touched_artifacts: Run AutoDream hygiene checks on touched rules plus JSON/BOM checks on notes.jsonl and sidecar.json.
    run_audit: Orchestrate read-only audit report printing.
    run_self_test: Assert-based self-check covering log parsing, pricing, and multi-phase transcript summary.
"""

import argparse
import json
import re
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

TZ_CST = timezone(timedelta(hours=8))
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
    """Import sync_usage and scan_recent_sessions helpers lazily without modifying sys.path globally twice."""
    for path_dir in (PATH_QUOTA_HUB / "collector", PATH_SIDECAR_DIR):
        s_dir = str(path_dir)
        if path_dir.is_dir() and s_dir not in sys.path:
            sys.path.insert(0, s_dir)
    import scan_recent_sessions as srs  # type: ignore
    import sync_usage  # type: ignore

    return sync_usage, srs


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
        # Allow passing a full UUID that is not in events/sidecar.log (e.g., manual test run).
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


def summarize_transcript(path_brain: Path, cid: str, dict_pricing: dict, extract_step_fn) -> dict:
    """Parse transcript.jsonl (+ transcript_full.jsonl for send_message) by USER_INPUT phases."""
    path_t = path_brain / cid / ".system_generated" / "logs" / "transcript.jsonl"
    path_f = path_brain / cid / ".system_generated" / "logs" / "transcript_full.jsonl"
    if not path_t.exists():
        fail(f"找不到会话日志：{path_t}")
    lline = path_t.read_text(encoding="utf-8", errors="replace").splitlines()
    lfull = path_f.read_text(encoding="utf-8", errors="replace").splitlines() if path_f.exists() else lline

    phase = 0
    dict_phases: dict[int, dict] = {}
    lerror: list[dict] = []
    lpath_edited: list[str] = []
    lremember: list[str] = []
    lremember_over: list[tuple[int, str]] = []
    lsend_msg: list[str] = []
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

    for idx, raw_ln in enumerate(lline, 1):
        if not raw_ln.strip():
            continue
        dict_rec = json.loads(raw_ln)
        step_type = str(dict_rec.get("type") or "")
        ts = str(dict_rec.get("created_at") or "")
        if step_type == "USER_INPUT":
            expect_deja_cli = False
            phase += 1
            dict_p = _ensure_phase(phase)
            raw_full = json.loads(lfull[idx - 1]).get("content") if idx <= len(lfull) else dict_rec.get("content")
            m_req = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", str(raw_full or ""), re.S)
            u_txt = (m_req.group(1) if m_req else str(raw_full or "")).strip()
            dict_p["user_text"] = re.sub(r"\s+", " ", u_txt)[:140]
            if not dict_p["t_start"]:
                dict_p["t_start"] = ts
        if dict_rec.get("error"):
            lerror.append({"phase": phase, "line": idx, "ts": ts, "error": str(dict_rec.get("error"))[:220]})
        if step_type == "GENERIC" and expect_deja_cli and dict_rec.get("exit_code") == 0:
            # Only count successful CLI outputs matching "deja: remembered" so failed retries and --help never inflate counts.
            raw_cli = json.loads(lfull[idx - 1]).get("content") if idx <= len(lfull) else dict_rec.get("content")
            for hit in re.findall(r"deja:\s*remembered[^\r\n]*", str(raw_cli or "")):
                lremember.append(f"[CLI] {hit.strip()}"[:160])
        if step_type == "PLANNER_RESPONSE":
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
            lfull_tc = (json.loads(lfull[idx - 1]).get("tool_calls") or []) if idx <= len(lfull) else []
            for tc_idx, tc in enumerate(dict_rec.get("tool_calls") or []):
                name = str(tc.get("name") or "")
                dict_args = tc.get("args") or {}
                if name in ("edit_file", "write_file"):
                    target = str(dict_args.get("Path") or "").strip('"')
                    if target and target not in lpath_edited:
                        lpath_edited.append(target)
                elif name == "mcp_deja_deja" and "remember" in str(dict_args.get("mode") or ""):
                    s_q = str(dict_args.get("q") or "").strip('"')
                    if tc_idx < len(lfull_tc) and lfull_tc[tc_idx].get("name") == "mcp_deja_deja":
                        s_fq = str((lfull_tc[tc_idx].get("args") or {}).get("q") or "").strip('"')
                        if len(s_fq) > len(s_q):
                            s_q = s_fq
                    lremember.append(s_q[:160])
                    if len(s_q) > 220:
                        lremember_over.append((len(s_q), s_q[:90]))
                elif name == "call_mcp_tool" and "deja" in str(dict_args.get("ServerName") or "").lower():
                    raw_margs = dict_args.get("Arguments")
                    if isinstance(raw_margs, dict) and "remember" in str(raw_margs.get("mode") or ""):
                        s_q = str(raw_margs.get("q") or "").strip('"')
                        lremember.append(s_q[:160])
                        if len(s_q) > 220:
                            lremember_over.append((len(s_q), s_q[:90]))
                    elif isinstance(raw_margs, str) and "remember" in raw_margs:
                        lremember.append(raw_margs.strip('"')[:160])
                elif name == "run_command":
                    # Read full CommandLine from transcript_full.jsonl because long inline scripts truncate in transcript.jsonl.
                    cmd_str = str(dict_args.get("CommandLine") or "")
                    if idx <= len(lfull):
                        dict_frec = json.loads(lfull[idx - 1])
                        for ftc in dict_frec.get("tool_calls") or []:
                            if ftc.get("name") == "run_command":
                                cmd_str += "\n" + str((ftc.get("args") or {}).get("CommandLine") or "")
                    if re.search(r"\bdeja(?:\.exe)?\b", cmd_str, re.I) and re.search(r"\bremember\b", cmd_str, re.I):
                        expect_deja_cli = True
                elif name == "send_message":
                    if idx <= len(lfull):
                        dict_frec = json.loads(lfull[idx - 1])
                        for ftc in dict_frec.get("tool_calls") or []:
                            if ftc.get("name") == "send_message":
                                msg = str((ftc.get("args") or {}).get("Message") or "").strip()
                                if msg:
                                    lsend_msg.append(msg)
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


def audit_touched_artifacts(lpath_edited: list[str], path_notes: Path, path_sidecar: Path, check_rule_fn) -> dict:
    """Run AutoDream checks on edited .agents/rules/*.md plus JSON/BOM validation on notes.jsonl and sidecar.json."""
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

    dict_notes = {"exists": path_notes.exists(), "lines": 0, "bom": False, "lbad": []}
    if path_notes.exists():
        raw_n = path_notes.read_bytes()
        dict_notes["bom"] = raw_n.startswith(b"\xef\xbb\xbf")
        lln = raw_n.decode("utf-8", errors="replace").splitlines()
        dict_notes["lines"] = len(lln)
        for i, ln in enumerate(lln, 1):
            try:
                json.loads(ln)
            except json.JSONDecodeError as exc:
                dict_notes["lbad"].append(f"L{i}:{exc}")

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
    sync_usage, srs = load_external_helpers()
    dict_pricing = json.loads(path_pricing.read_text(encoding="utf-8"))
    lrun = load_sidecar_runs(path_events, path_log)
    target_cid, dict_run = resolve_target_run(lrun, conv_id, date_cst)
    dict_main = summarize_transcript(path_brain, target_cid, dict_pricing, sync_usage.extract_sanitized_step)
    trigger_ts = dict_run["trigger_ts"] if dict_run else 0.0
    lsub_meta, lwin = get_subagents_and_window(path_db, target_cid, trigger_ts)
    lsub_sum = [
        {**meta, **summarize_transcript(path_brain, meta["id"], dict_pricing, sync_usage.extract_sanitized_step)}
        for meta in lsub_meta
    ]
    dict_art = audit_touched_artifacts(dict_main["lpath_edited"], srs.get_notes_path(), path_sidecar, srs.check_rule_hygiene)
    ### to here

    ### main
    print("================ 📊 Daily Memory Hygiene 只读审计报告")
    trig_str = f"{dict_run['trigger_utc']} UTC (CST {dict_run['date_cst']})" if dict_run else "(手动指定)"
    print(f"📍 目标会话 : {target_cid} | 触发: {trig_str}")

    first_phase_usd = dict_main["lphase"][0]["usd"] if dict_main["lphase"] else 0.0
    sub_total_usd = sum(s["total_usd"] for s in lsub_sum)
    print("\n--- 1. 主会话分阶段（首轮 08:00 定时 / Run Now 巡检 vs 后续人工确认轮） ---")
    for dict_p in dict_main["lphase"]:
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

    print(
        f"\n💰 费用汇总 : 首轮自动巡检 = ${first_phase_usd + sub_total_usd:.4f} "
        f"(主首轮 ${first_phase_usd:.4f} + 子代理 ${sub_total_usd:.4f}) | "
        f"全会话累计 = ${dict_main['total_usd'] + sub_total_usd:.4f}"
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
    if dict_main.get("lremember_over"):
        for n_len, s_prev in dict_main["lremember_over"]:
            print(f"  ⚠️  deja 写入超 220 字上限 ({n_len} 字): {s_prev}...")
    elif dict_main["lremember"]:
        print(f"  ✅ 本轮写入的 {len(dict_main['lremember'])} 条 deja 笔记均 <= 220 字")
    print(f"  {'✅' if dict_sc['valid'] and not dict_sc['bom'] else '❌'} sidecar.json: valid={dict_sc['valid']}, bom={dict_sc['bom']}, grants={dict_sc['grants']}")

    print(f"\n--- 5. 触发窗口周边会话（前24h ~ 后15m，共 {len(lwin)} 条，供漏扫与竞态核对） ---")
    for dict_w in lwin:
        tag = f"sub({dict_w['agent_name']})->{dict_w['parent_id'][:8]}" if dict_w["parent_id"] else "root"
        print(f"  {dict_w['id'][:8]} | {tag:22s} | st={dict_w['steps']:3d} | {dict_w['mtime']} | {dict_w['title'][:42]}")
    ### to here
    return 0


def run_self_test() -> int:
    """Assert-based self-check for sidecar.log parsing, pricing, and multi-phase transcript summary."""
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
        # Verify events/*.json merges with sidecar.log and captures newer Run Now runs missing from sidecar.log.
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

        cid = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        path_logs = path_tmp / cid / ".system_generated" / "logs"
        path_logs.mkdir(parents=True, exist_ok=True)
        lrec = [
            {"type": "USER_INPUT", "created_at": "2026-12-08T12:00:17Z", "content": "<USER_REQUEST>run</USER_REQUEST>"},
            {
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-12-08T12:00:18Z",
                "model": "gemini-4-neon-xhigh",
                "input_tokens": 100_000,
                "cache_read_tokens": 0,
                "output_tokens": 10_000,
                "tool_calls": [
                    {"name": "edit_file", "args": {"Path": '"F:/demo/.agents/rules/a.md"'}},
                    {"name": "mcp_deja_deja", "args": {"mode": '"remember"', "q": '"' + ("超" * 230) + '"'}},
                    {"name": "run_command", "args": {"CommandLine": '"deja remember --help"'}},
                ],
            },
            {"type": "GENERIC", "created_at": "2026-12-08T12:00:18Z", "exit_code": 0, "content": "Usage:\n  deja remember \"text\""},
            {"type": "GENERIC", "created_at": "2026-12-08T12:00:19Z", "error": "sample hook deny"},
            {"type": "USER_INPUT", "created_at": "2026-12-09T07:55:00Z", "content": "<USER_REQUEST>确认执行</USER_REQUEST>"},
            {
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-12-09T07:55:03Z",
                "model": "gemini-4-neon-xhigh",
                "input_tokens": 10_000,
                "cache_read_tokens": 0,
                "output_tokens": 1_000,
                "tool_calls": [{"name": "run_command", "args": {"CommandLine": '"python -c \'deja remember\'"'}}],
            },
            {"type": "GENERIC", "created_at": "2026-12-09T07:55:04Z", "exit_code": 1, "content": "AssertionError: Too long"},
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
                "content": "Command output:\ndeja: remembered under scratch/sys_ops — ok\ndeja: remembered under scratch/ai_agent — ok\n",
            },
        ]
        (path_logs / "transcript.jsonl").write_text("\n".join(json.dumps(r) for r in lrec) + "\n", encoding="utf-8")

        def _fake_extract(rec, _kind, _cid):
            return {
                "model": rec["model"],
                "input_tokens": rec["input_tokens"],
                "cache_read_tokens": rec["cache_read_tokens"],
                "output_tokens": rec["output_tokens"],
            }

        dict_sum = summarize_transcript(path_tmp, cid, dict_pricing, _fake_extract)
        assert len(dict_sum["lphase"]) == 2 and dict_sum["total_turns"] == 3, dict_sum
        assert len(dict_sum["lerror"]) == 1 and dict_sum["lpath_edited"] == ["F:/demo/.agents/rules/a.md"], dict_sum
        assert len(dict_sum["lremember"]) == 3, dict_sum
        assert len(dict_sum["lremember_over"]) == 1 and dict_sum["lremember_over"][0][0] == 230, dict_sum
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
