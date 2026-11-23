#!/usr/bin/env python3
"""Antigravity (agy) PreToolUse skill 门：做受管动作前，若对应 skill 未加载则拦一次。

复用 Claude Code 同款规则表 `gate.json`（gates / command_gates / tool_gates），
只适配 agy 的 camelCase stdin/stdout 契约与工具命名。

设计取舍
--------
* 判"已加载"认 transcript 里实际读取过 `<skill>/SKILL.md`（兼容正/反斜杠及 JSON 双反斜杠
  转义），不 grep 裸 skill 名：启动提示词里的 <skills> 清单含全部 skill 名，grep 名字会假阳性。
* 每个 skill 每会话（conversationId）最多拦一次（two-try），防止模型不配合时死循环。
* 放行时不输出任何内容直接 exit 0（同 fuyu-agent-approval.ps1）：既不覆盖用户
  settings.json 里的 `permissions.deny`/`ask`，也避免输出 `{}` 因缺 `decision` 被
  agy 当作默认 deny；仅拦截时输出 `{"decision": "deny", "reason": "..."}`。
* 表坏了或入参非法一律 fail-open 放行，避免把整个会话锁死。

Functions:
    get_gate_table          -- 读取 gate.json 中的指定规则表
    get_write_target        -- 从 write_file/edit_file/run_command 提取写入目标路径
    is_match                -- 按模式形状匹配 basename 或完整 posix 路径
    get_required_skill      -- 路径命中的 skill 列表
    get_command_gated_skill -- shell 命令命中的 skill 列表
    get_tool_gated_skill    -- MCP 工具名命中的 skill 列表
    get_loaded_skill        -- 从 transcript 判定本会话已读取 SKILL.md 的 skill 集合
    get_installed_skill     -- 只保留本机已安装的 skill
    check_tool_call         -- 汇总单次 PreToolUse 判定结果（供 main 与单测复用）
"""

import fnmatch
import json
import os
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PATH_SELF = Path(__file__).resolve()
PATH_GATE = PATH_SELF.parent / "gate.json"

LWRITE_TOOL = ["write_file", "edit_file"]
LSHELL_TOOL = ["run_command"]
LMCP_TOOL = ["call_mcp_tool"]

# 仅提取 shell 真正往文件写的重定向 / tee / sed -i 目标，避免 grep ... 2>/dev/null 误判。
RE_SHELL_TARGET = re.compile(
    r"""(?:>>?|\btee\b(?:\s+-a)?)\s*['"]?([^\s'"|;&<>]+)"""
    r"""|\bsed\s+-i\S*\s+[^|;&]*?['"]?([^\s'"|;&<>]+)\s*(?:$|[|;&])"""
)


def get_gate_table(path_gate, key):
    """读规则表中的一张（gates / command_gates / tool_gates）；表坏了就放行。"""
    try:
        dict_raw = json.loads(path_gate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    dict_gate = dict_raw.get(key)
    return dict_gate if isinstance(dict_gate, dict) else {}


def get_write_target(dict_call):
    """从 agy toolCall 中提取写入目标路径列表。"""
    tool_name = str(dict_call.get("name") or "")
    dict_args = dict_call.get("args") or {}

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


def is_match(target, pattern):
    """glob 匹配：去掉 **/ 后不含 / 的按文件名比，含 / 的按完整 posix 路径比。"""
    tail = pattern[3:] if pattern.startswith("**/") else pattern
    if "/" not in tail:
        return fnmatch.fnmatch(target.rsplit("/", 1)[-1], tail)
    return fnmatch.fnmatch(target, pattern)


def get_required_skill(path_target, dict_gate):
    """返回该写入目标命中的 skill 名列表。"""
    target = str(path_target).replace("\\", "/")
    lskill = []
    for skill, lpattern in dict_gate.items():
        if any(is_match(target, pattern) for pattern in lpattern):
            lskill.append(skill)
    return lskill


def get_command_gated_skill(dict_call, dict_cmd_gate):
    """shell 命令本身命中规则时要求的 skill。"""
    if str(dict_call.get("name") or "") not in LSHELL_TOOL:
        return []
    dict_args = dict_call.get("args") or {}
    command = " ".join(str(dict_args.get("CommandLine") or dict_args.get("command") or "").split())
    return [
        skill
        for skill, lpattern in dict_cmd_gate.items()
        if any(fnmatch.fnmatch(command, pattern) for pattern in lpattern)
    ]


def get_tool_gated_skill(dict_call, dict_tool_gate):
    """MCP 工具调用命中的 skill：把 call_mcp_tool(ServerName, ToolName) 拼回 mcp__<srv>__<tool> 复用 gate.json。"""
    tool_name = str(dict_call.get("name") or "")
    if tool_name in LMCP_TOOL:
        dict_args = dict_call.get("args") or {}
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


def get_loaded_skill(path_transcript, lcandidate):
    """从 agy transcript 里识别本会话已经读取过 SKILL.md 的 skill 集合。"""
    if not path_transcript or not path_transcript.is_file():
        return set()
    # compact transcript 可能截断字段，必要时一并读同目录的 transcript_full.jsonl。
    lpath_log = [path_transcript]
    path_full = path_transcript.parent / "transcript_full.jsonl"
    if path_full.is_file() and path_full != path_transcript:
        lpath_log.append(path_full)

    text_norm = ""
    for path_log in lpath_log:
        raw = path_log.read_text(encoding="utf-8", errors="replace")
        # JSON 字符串里的 Windows 反斜杠可能是 \\ 或 \\\\，统一归一化为 / 后精确匹配。
        text_norm += raw.replace("\\\\", "/").replace("\\", "/") + "\n"

    sloaded = set()
    for skill in lcandidate:
        # 必须带 read_file 读取到具体 SKILL.md，且排除系统提示词 <skills> 列表里的路径声明：
        # agy transcript 中 read_file 入参通常出现 "Path": ".../<skill>/SKILL.md"。
        pat = re.compile(
            r'"Path"\s*:\s*"[^"]*/' + re.escape(skill) + r'/SKILL\.md"',
            re.IGNORECASE,
        )
        if pat.search(text_norm):
            sloaded.add(skill)
    return sloaded


def get_installed_skill(lskill, dict_payload):
    """只留本机 agy 实际安装并可加载的 skill（zcm6 无 windows-only skills，避免白拦）。"""
    try:
        path_home = Path.home()
    except RuntimeError:
        return lskill
    path_cwd = Path(dict_payload.get("cwd") or ".")
    lpath_root = [
        path_home / ".gemini" / "config" / "skills",
        path_home / ".gemini" / "antigravity-cli" / "skills",
        path_home / ".gemini" / "skills",
        path_cwd / ".agents" / "skills",
    ]
    return [
        skill
        for skill in lskill
        if any((path_root / skill / "SKILL.md").is_file() for path_root in lpath_root)
    ]


def check_tool_call(dict_payload, path_gate=PATH_GATE, path_marker_dir=None):
    """评估单次 PreToolUse 事件，返回应写到 stdout 的 JSON dict。"""
    dict_call = dict_payload.get("toolCall") or {}
    if not dict_call:
        return {}

    lrequired = []
    lhit = []

    dict_gate = get_gate_table(path_gate, "gates")
    for path_target in get_write_target(dict_call):
        lskill = get_required_skill(path_target, dict_gate)
        if lskill:
            lhit.append(f"写 {path_target}")
            lrequired += [s for s in lskill if s not in lrequired]

    lcmd_skill = get_command_gated_skill(dict_call, get_gate_table(path_gate, "command_gates"))
    if lcmd_skill:
        cmd_preview = str((dict_call.get("args") or {}).get("CommandLine") or "")[:40]
        lhit.append(f"跑 {cmd_preview}")
        lrequired += [s for s in lcmd_skill if s not in lrequired]

    ltool_skill = get_tool_gated_skill(dict_call, get_gate_table(path_gate, "tool_gates"))
    if ltool_skill:
        dict_args = dict_call.get("args") or {}
        srv = dict_args.get("ServerName") or dict_call.get("name")
        lhit.append(f"调 {srv}")
        lrequired += [s for s in ltool_skill if s not in lrequired]

    if not lrequired:
        return {}

    path_transcript = Path(dict_payload.get("transcriptPath") or "")
    sloaded = get_loaded_skill(path_transcript, lrequired)
    lmissing = get_installed_skill([s for s in lrequired if s not in sloaded], dict_payload)
    if not lmissing:
        return {}

    # 每个 skill 每会话最多拦一次，避免模型死循环。
    if path_marker_dir is None:
        path_marker_dir = Path(os.environ.get("TEMP") or os.environ.get("TMPDIR") or "/tmp")
    conv_id = str(dict_payload.get("conversationId") or "unknown")
    lblock = [
        skill
        for skill in lmissing
        if not (path_marker_dir / f"agy-skillgate-{conv_id}-{skill}").exists()
    ]
    if not lblock:
        return {}

    for skill in lblock:
        try:
            (path_marker_dir / f"agy-skillgate-{conv_id}-{skill}").write_text("", encoding="utf-8")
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
    except (ValueError, OSError):
        sys.exit(0)

    dict_out = check_tool_call(dict_payload)
    if dict_out:
        print(json.dumps(dict_out, ensure_ascii=False))
### to here
