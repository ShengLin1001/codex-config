#!/usr/bin/env python3
"""Antigravity (agy) PreToolUse skill 门：做受管动作前，若对应 skill 未加载则拦一次。

复用 Claude Code 同款规则表 `gate.json`（gates / content_gates / command_gates / tool_gates），
只适配 agy 的 camelCase stdin/stdout 契约与工具命名。

设计取舍
--------
* 判"已加载"逐行解析轻量 `transcript.jsonl` 中 `type == "PLANNER_RESPONSE"` 的
  `read_file`/`view_file` 调用入参 `args.Path`（脱去 agy 二次 JSON 引号转义后归一化匹配
  `(?:^|/)<skill>/SKILL.md$`），不全文 grep 也不扫 `transcript_full.jsonl`：
  既彻底避免读源码/改 SKILL.md 假阳性绕过，也避免大文件拖慢导致 10s 超时。
* 压缩上下文重置：agy 压缩时写入 `type == "CHECKPOINT"` 且不自动重注入旧 SKILL.md；
  每遇到一条 `CHECKPOINT` 即清空 `sloaded` 并递增 `compact_epoch`，marker 带轮次后缀
  `-c{epoch}-`，保证压缩后首次再碰受管动作时按需重读最新 SKILL.md。
* `content_gates`：写/改受管文件时同时检查本次写入内容与（edit 时）目标磁盘原文件前 64 KB，
  解决科研脚本按物理量命名（如 `annni_kappa.py`、`run.sh`）导致的路径门禁漏报与 `config.py` 误报。
* `windows-mcp` 与 Claude 侧一致：任何工具调用都要求先加载 p-windows-desktop（不豁免只读工具）。
* 每个 skill 每轮上下文最多拦一次（two-try），防止模型不配合时死循环。
* 放行时不输出任何内容直接 exit 0；仅拦截时输出 `{"decision": "deny", "reason": "..."}`。
* 全入口 fail-open：stdin 编码、JSON 格式或意外字段类型异常一律放行，避免锁死会话。

Functions:
    get_gate_table          -- 读取 gate.json 中的指定规则表
    get_write_target        -- 从 write_file/edit_file/run_command 提取写入目标路径
    get_write_content_text  -- 提取本次写入/编辑内容（edit 时附带磁盘原文件前 64 KB）
    is_match                -- 按模式形状匹配 basename 或完整/相对 posix 路径
    get_required_skill      -- 路径命中的 skill 列表
    get_content_gated_skill -- 内容特征命中的 skill 列表
    get_command_gated_skill -- shell 命令命中的 skill 列表（忽略大小写）
    get_tool_gated_skill    -- MCP 工具名命中的 skill 列表
    unwrap_quoted_path      -- 解包 agy transcript.jsonl 中被二次 JSON 引号转义的 Path
    get_transcript_state    -- 解析 transcript.jsonl，返回 (当前压缩轮次已加载 skill 集合, compact_epoch)
    get_installed_skill     -- 只保留本机 agy 实际安装的 skill
    check_tool_call         -- 汇总单次 PreToolUse 判定结果（供 main 与单测复用）
"""

import fnmatch
import json
import os
import re
import sys
from pathlib import Path

sys.stdin.reconfigure(encoding="utf-8", errors="replace")
sys.stdout.reconfigure(encoding="utf-8", errors="replace", newline="\n")

PATH_SELF = Path(__file__).resolve()
PATH_GATE = PATH_SELF.parent / "gate.json"

LWRITE_TOOL = ["write_file", "edit_file"]
LSHELL_TOOL = ["run_command"]
LMCP_TOOL = ["call_mcp_tool"]
LREAD_TOOL = ["read_file", "view_file"]
MAX_PEEK_BYTES = 65536

# 仅提取 shell 真正往文件写的重定向 / tee / sed -i 目标，避免 grep ... 2>/dev/null 误判。
RE_SHELL_TARGET = re.compile(
    r"""(?:>>?|\btee\b(?:\s+-a)?)\s*['"]?([^\s'"|;&<>]+)"""
    r"""|\bsed\s+-i\S*\s+[^|;&]*?['"]?([^\s'"|;&<>]+)\s*(?:$|[|;&])"""
)
RE_RESTORED_SKILLS = re.compile(r"<!--\s*agy-compact-restored-skills:\s*([^>]*?)\s*-->")


def get_gate_table(path_gate, key):
    """读规则表中的一张（gates / content_gates / command_gates / tool_gates）；表坏了就放行。"""
    try:
        dict_raw = json.loads(path_gate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    dict_gate = dict_raw.get(key)
    return dict_gate if isinstance(dict_gate, dict) else {}


def get_write_target(dict_call):
    """从 agy toolCall 中提取写入目标路径列表。"""
    tool_name = str(dict_call.get("name") or "")
    dict_args = dict_call.get("args")
    if not isinstance(dict_args, dict):
        return []

    if tool_name in LWRITE_TOOL:
        target = dict_args.get("Path") or dict_args.get("path") or ""
        return [str(target)] if target else []

    if tool_name in LSHELL_TOOL:
        command = str(dict_args.get("CommandLine") or dict_args.get("command") or "")
        return [
            group
            for ltuple in RE_SHELL_TARGET.findall(command)
            for group in ltuple
            if group
        ]

    return []


def get_write_content_text(dict_call, path_target):
    """提取写/改操作关联的文本内容；edit_file 顺带读磁盘原文件前 64 KB 以识别顶部 import。"""
    tool_name = str(dict_call.get("name") or "")
    dict_args = dict_call.get("args")
    if not isinstance(dict_args, dict):
        return ""

    lchunk = []
    if tool_name == "write_file":
        lchunk.append(str(dict_args.get("Content") or dict_args.get("content") or ""))
    elif tool_name == "edit_file":
        lchunk.append(str(dict_args.get("Replacement") or dict_args.get("replacement") or ""))
        lchunk.append(str(dict_args.get("Target") or dict_args.get("target") or ""))
        for dict_edit in dict_args.get("Edits") or []:
            if isinstance(dict_edit, dict):
                lchunk.append(str(dict_edit.get("Replacement") or dict_edit.get("replacement") or ""))
                lchunk.append(str(dict_edit.get("Target") or dict_edit.get("target") or ""))
        try:
            path_file = Path(path_target)
            if path_file.is_file():
                with path_file.open("r", encoding="utf-8", errors="replace") as fh:
                    lchunk.append(fh.read(MAX_PEEK_BYTES))
        except OSError:
            pass
    elif tool_name in LSHELL_TOOL:
        lchunk.append(str(dict_args.get("CommandLine") or dict_args.get("command") or ""))

    return "\n".join(chunk for chunk in lchunk if chunk)


def is_match(target, pattern):
    """glob 匹配：去掉 **/ 后不含 / 的按文件名比，含 / 的同时兼容绝对与相对 posix 路径。"""
    tail = pattern[3:] if pattern.startswith("**/") else pattern
    if "/" not in tail:
        return fnmatch.fnmatch(target.rsplit("/", 1)[-1], tail)
    return fnmatch.fnmatch(target, pattern) or fnmatch.fnmatch(target, tail)


def get_required_skill(path_target, dict_gate):
    """返回该写入目标路径命中的 skill 名列表。"""
    target = str(path_target).replace("\\", "/")
    lskill = []
    for skill, lpattern in dict_gate.items():
        if any(is_match(target, pattern) for pattern in lpattern):
            lskill.append(skill)
    return lskill


def is_test_fixture_file(path_target):
    """单测脚本（test_*.py / *_test.py）常含规则夹具字符串，豁免内容门禁。"""
    name = str(path_target).replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def get_content_gated_skill(path_target, text_content, dict_content_gate):
    """返回该写入目标按内容特征命中的 skill 名列表。"""
    if not text_content or not dict_content_gate or is_test_fixture_file(path_target):
        return []
    target = str(path_target).replace("\\", "/")
    lskill = []
    for skill, dict_rule in dict_content_gate.items():
        if not isinstance(dict_rule, dict):
            continue
        lfile = dict_rule.get("files") or []
        ltoken = dict_rule.get("tokens") or []
        if lfile and not any(is_match(target, pat) for pat in lfile):
            continue
        if any(token in text_content for token in ltoken):
            lskill.append(skill)
    return lskill


def get_command_gated_skill(dict_call, dict_cmd_gate):
    """shell 命令本身命中规则时要求的 skill（跨平台统一忽略大小写）。"""
    if str(dict_call.get("name") or "") not in LSHELL_TOOL:
        return []
    dict_args = dict_call.get("args")
    if not isinstance(dict_args, dict):
        return []
    command_low = " ".join(str(dict_args.get("CommandLine") or dict_args.get("command") or "").split()).lower()
    return [
        skill
        for skill, lpattern in dict_cmd_gate.items()
        if any(fnmatch.fnmatchcase(command_low, pattern.lower()) for pattern in lpattern)
    ]


def get_tool_gated_skill(dict_call, dict_tool_gate):
    """MCP 工具调用命中的 skill：把 call_mcp_tool(ServerName, ToolName) 拼回 mcp__<srv>__<tool> 复用 gate.json。"""
    tool_name = str(dict_call.get("name") or "")
    if tool_name in LMCP_TOOL:
        dict_args = dict_call.get("args")
        if not isinstance(dict_args, dict):
            return []
        server = str(dict_args.get("ServerName") or "")
        mcp_tool = str(dict_args.get("ToolName") or "")
        full_name = f"mcp__{server}__{mcp_tool}" if server else mcp_tool
    else:
        full_name = tool_name
    return [
        skill
        for skill, lpattern in dict_tool_gate.items()
        if any(fnmatch.fnmatch(full_name, pattern) for pattern in lpattern)
    ]


def unwrap_quoted_path(raw_val):
    """解包 agy transcript.jsonl 中可能被二次 JSON 引号转义的 Path 字符串。"""
    text = str(raw_val or "").strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        try:
            decoded = json.loads(text)
            if isinstance(decoded, str):
                text = decoded
        except ValueError:
            text = text[1:-1]
    return text.replace("\\", "/")


def get_transcript_state(path_transcript, lcandidate):
    """逐行解析 transcript.jsonl，返回 (当前压缩轮次已加载 skill 集合, compact_epoch)。

    遇到 `type == "CHECKPOINT"` 时清空已加载集合并递增轮次，确保压缩后重新要求加载。
    必须扫到文件尾而不能提前 break，否则会漏掉后续的 CHECKPOINT。
    """
    if not path_transcript or not path_transcript.is_file() or not lcandidate:
        return set(), 0

    scandidate = set(lcandidate)
    sloaded = set()
    compact_epoch = 0

    try:
        with path_transcript.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if (
                    "SKILL.md" not in line
                    and '"USER_INPUT"' not in line
                    and '"CHECKPOINT"' not in line
                    and "agy-compact-restored-skills:" not in line
                ):
                    continue
                try:
                    dict_rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(dict_rec, dict):
                    continue

                rec_type = dict_rec.get("type")
                if rec_type not in ("USER_INPUT", "PLANNER_RESPONSE", "CHECKPOINT") and "agy-compact-restored-skills:" in line:
                    for match in RE_RESTORED_SKILLS.finditer(line):
                        for raw_skill in match.group(1).split(","):
                            skill = raw_skill.strip()
                            if skill in scandidate:
                                sloaded.add(skill)
                if rec_type == "CHECKPOINT":
                    compact_epoch += 1
                    sloaded.clear()
                    continue

                if rec_type == "PLANNER_RESPONSE":
                    lcall = dict_rec.get("tool_calls") or []
                    for dict_tc in lcall:
                        if not isinstance(dict_tc, dict):
                            continue
                        if dict_tc.get("name") not in LREAD_TOOL:
                            continue
                        dict_args = dict_tc.get("args")
                        if not isinstance(dict_args, dict):
                            continue
                        norm_path = unwrap_quoted_path(dict_args.get("Path") or dict_args.get("path"))
                        if not norm_path:
                            continue
                        low_path = norm_path.lower()
                        for skill in scandidate - sloaded:
                            suffix = f"/{skill.lower()}/skill.md"
                            if low_path.endswith(suffix) or low_path == f"{skill.lower()}/skill.md":
                                sloaded.add(skill)
                elif rec_type == "USER_INPUT":
                    content = str(dict_rec.get("content") or "")
                    for skill in scandidate - sloaded:
                        if re.search(rf"(?:^|\s)/{re.escape(skill)}(?:\s|$)", content):
                            sloaded.add(skill)
    except OSError:
        return sloaded, compact_epoch

    return sloaded, compact_epoch


def get_installed_skill(lskill, dict_payload, lpath_skill_root=None):
    """只留本机 agy 实际安装并可加载的 skill（zcm6 无 windows-only skills，避免白拦）。"""
    if lpath_skill_root is None:
        try:
            path_home = Path.home()
        except RuntimeError:
            return lskill
        path_cwd = Path(dict_payload.get("cwd") or ".")
        lpath_skill_root = [
            path_home / ".gemini" / "config" / "skills",
            path_home / ".gemini" / "antigravity-cli" / "skills",
            path_home / ".gemini" / "skills",
            path_cwd / ".agents" / "skills",
        ]
    return [
        skill
        for skill in lskill
        if any((path_root / skill / "SKILL.md").is_file() for path_root in lpath_skill_root)
    ]


def check_tool_call(dict_payload, path_gate=PATH_GATE, path_marker_dir=None, lpath_skill_root=None):
    """评估单次 PreToolUse 事件，返回应写到 stdout 的 JSON dict（空 dict 表示放行）。"""
    if not isinstance(dict_payload, dict):
        return {}
    dict_call = dict_payload.get("toolCall")
    if not isinstance(dict_call, dict) or not dict_call:
        return {}

    lrequired = []
    lhit = []

    dict_gate = get_gate_table(path_gate, "gates")
    dict_content_gate = get_gate_table(path_gate, "content_gates")
    for path_target in get_write_target(dict_call):
        lskill = get_required_skill(path_target, dict_gate)
        if dict_content_gate:
            text_content = get_write_content_text(dict_call, path_target)
            for skill in get_content_gated_skill(path_target, text_content, dict_content_gate):
                if skill not in lskill:
                    lskill.append(skill)
        if lskill:
            lhit.append(f"写 {path_target}")
            lrequired += [s for s in lskill if s not in lrequired]

    lcmd_skill = get_command_gated_skill(dict_call, get_gate_table(path_gate, "command_gates"))
    if lcmd_skill:
        dict_args = dict_call.get("args") if isinstance(dict_call.get("args"), dict) else {}
        cmd_preview = str(dict_args.get("CommandLine") or "")[:40]
        lhit.append(f"跑 {cmd_preview}")
        lrequired += [s for s in lcmd_skill if s not in lrequired]

    ltool_skill = get_tool_gated_skill(dict_call, get_gate_table(path_gate, "tool_gates"))
    if ltool_skill:
        dict_args = dict_call.get("args") if isinstance(dict_call.get("args"), dict) else {}
        srv = dict_args.get("ServerName") or dict_call.get("name")
        lhit.append(f"调 {srv}")
        lrequired += [s for s in ltool_skill if s not in lrequired]

    if not lrequired:
        return {}

    path_transcript = Path(str(dict_payload.get("transcriptPath") or ""))
    sloaded, compact_epoch = get_transcript_state(path_transcript, lrequired)

    # 每个 skill 每轮上下文（压缩后重置）最多拦一次，避免模型死循环。
    if path_marker_dir is None:
        path_marker_dir = Path(os.environ.get("TEMP") or os.environ.get("TMPDIR") or "/tmp")
    conv_id = str(dict_payload.get("conversationId") or "unknown")

    # 协同 restore_compacted_context_agy.py：压缩后已由 PreInvocation 注入原文的 skill 视为已加载。
    if compact_epoch > 0:
        path_restore_marker = path_marker_dir / f"agy-compact-restore-{conv_id}-c{compact_epoch}.json"
        if path_restore_marker.is_file():
            try:
                dict_restored = json.loads(path_restore_marker.read_text(encoding="utf-8"))
                for skill in dict_restored.get("restored_skills") or []:
                    if skill in lrequired:
                        sloaded.add(skill)
            except (OSError, ValueError, TypeError):
                pass

    lmissing = get_installed_skill(
        [s for s in lrequired if s not in sloaded],
        dict_payload,
        lpath_skill_root=lpath_skill_root,
    )
    if not lmissing:
        return {}

    lblock = [
        skill
        for skill in lmissing
        if not (path_marker_dir / f"agy-skillgate-{conv_id}-c{compact_epoch}-{skill}").exists()
    ]
    if not lblock:
        return {}

    for skill in lblock:
        try:
            (path_marker_dir / f"agy-skillgate-{conv_id}-c{compact_epoch}-{skill}").write_text("", encoding="utf-8")
        except OSError:
            pass

    reason = (
        f"⚠️  {'、'.join(lhit)} 前必须先加载 skill：{', '.join(lblock)}。"
        f"请先用 read_file 读取对应 SKILL.md 后再重做这次操作。"
    )
    return {"decision": "deny", "reason": reason}


### ================ main ================
if __name__ == "__main__":
    try:
        dict_payload = json.load(sys.stdin)
        dict_out = check_tool_call(dict_payload)
        if dict_out:
            sys.stdout.write(json.dumps(dict_out, ensure_ascii=False) + "\n")
    except Exception:
        # fail-open：任何意外异常一律放行，绝不锁死用户会话
        sys.exit(0)
### to here
