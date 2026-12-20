#!/usr/bin/env python3
"""PreToolUse 门：做受管动作前，若对应 skill 未加载则拦一次。

对所有 skill 通用 —— 规则表在同目录 `gate.json`，加新 skill 只改那张表，不动本文件。
四类规则：`gates` 按**写入目标路径**判，`content_gates` 按**写入/编辑内容特征**判，
`command_gates` 按 **shell 命令**（忽略大小写）判，`tool_gates` 按**工具名**判。

设计取舍
--------
* **判"已加载"认 transcript 里真实的 `Skill` tool_use 或压缩后 Claude Code 原生重挂的
  `invoked_skills` attachment**，不裸 grep skill 名：启动清单含所有 skill 名，裸 grep 必假阳性。
* **压缩上下文重置**：每遇到 `type="system", subtype="compact_boundary"` 即清空 `sloaded`
  并递增 `compact_epoch`，marker 带轮次 `-c{epoch}-`。若 Claude Code 随后经 `invoked_skills`
  成功挂回该 skill 则直接放行；若因预算上限/resume 被丢弃，则在下次碰受管动作时重拦 1 次。
* **`content_gates`**：写/改受管文件时同时检查本次写入内容与（Edit 时）目标磁盘原文件前 64 KB，
  解决科研脚本按物理量命名（如 `annni_kappa.py`、`run.sh`）导致的路径门禁漏报与 `config.py` 误报。
* **每个 skill 每轮上下文最多拦一次**（two-try），防止模型不配合时死循环。
* 规则表放 `gate.json` 而不是各 skill 的 frontmatter `metadata:`，保持 SKILL.md 跨 agent 兼容。

出参遵循 Claude Code PreToolUse 约定：exit 2 阻断，消息走 stderr。
"""

import fnmatch
import json
import os
import re
import sys
from pathlib import Path

# 拦截消息是这道门的全部价值，不能因为宿主没给 PYTHONIOENCODING 就被转义成 \uXXXX。
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

PATH_GATE = Path(__file__).resolve().parent / "gate.json"

LWRITE_TOOL = ["Write", "Edit", "NotebookEdit"]
LSHELL_TOOL = ["Bash", "PowerShell"]
MAX_PEEK_BYTES = 65536

# shell 里"往文件写"的判据：重定向 / tee / sed -i 的目标必须是文件路径。
RE_SHELL_TARGET = re.compile(
    r"""(?:>>?|\btee\b(?:\s+-a)?)\s*['"]?([^\s'"|;&<>]+)"""
    r"""|\bsed\s+-i\S*\s+[^|;&]*?['"]?([^\s'"|;&<>]+)\s*(?:$|[|;&])"""
)


def get_gate_table(path_gate, key):
    """读规则表中的一张；表坏了就放行 —— 门坏掉不该把整个会话锁死。"""
    try:
        dict_raw = json.loads(path_gate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    dict_gate = dict_raw.get(key)
    return dict_gate if isinstance(dict_gate, dict) else {}


def get_write_target(data):
    """从 tool_input 里取出这次要写的目标路径列表。"""
    tool_name = data.get("tool_name")
    tool_input = data.get("tool_input") or {}

    if tool_name in LWRITE_TOOL:
        target = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        return [target] if target else []

    if tool_name in LSHELL_TOOL:
        command = str(tool_input.get("command") or "")
        return [group for ltuple in RE_SHELL_TARGET.findall(command)
                for group in ltuple if group]

    return []


def get_write_content_text(data, path_target):
    """提取写/改操作关联文本；Edit 时顺带读磁盘原文件前 64 KB 以识别顶部 import。"""
    tool_name = data.get("tool_name")
    tool_input = data.get("tool_input") or {}
    lchunk = []

    if tool_name == "Write":
        lchunk.append(str(tool_input.get("content") or ""))
    elif tool_name == "Edit":
        lchunk.append(str(tool_input.get("new_string") or ""))
        lchunk.append(str(tool_input.get("old_string") or ""))
        try:
            path_file = Path(path_target)
            if path_file.is_file():
                with path_file.open("r", encoding="utf-8", errors="replace") as fh:
                    lchunk.append(fh.read(MAX_PEEK_BYTES))
        except OSError:
            pass
    elif tool_name == "NotebookEdit":
        lchunk.append(str(tool_input.get("new_source") or ""))
    elif tool_name in LSHELL_TOOL:
        lchunk.append(str(tool_input.get("command") or ""))

    return "\n".join(chunk for chunk in lchunk if chunk)


def is_match(target, pattern):
    """glob 匹配：去掉 **/ 后不含 / 的按文件名比，含 / 的同时兼容绝对与相对 posix 路径。"""
    tail = pattern[3:] if pattern.startswith("**/") else pattern
    if "/" not in tail:
        return fnmatch.fnmatch(target.rsplit("/", 1)[-1], tail)
    return fnmatch.fnmatch(target, pattern) or fnmatch.fnmatch(target, tail)


def get_required_skill(path_target, dict_gate):
    """返回该写入目标命中的 skill 名列表。"""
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


def get_command_gated_skill(data, dict_cmd_gate):
    """shell 命令本身命中规则时要求的 skill（跨平台统一忽略大小写）。"""
    if data.get("tool_name") not in LSHELL_TOOL:
        return []
    command_low = " ".join(str((data.get("tool_input") or {}).get("command") or "").split()).lower()
    return [skill for skill, lpattern in dict_cmd_gate.items()
            if any(fnmatch.fnmatchcase(command_low, pattern.lower()) for pattern in lpattern)]


def get_tool_gated_skill(data, dict_tool_gate):
    """工具名本身命中规则时要求的 skill（glob，如 `mcp__windows-mcp__*`）。"""
    tool_name = str(data.get("tool_name") or "")
    return [skill for skill, lpattern in dict_tool_gate.items()
            if any(fnmatch.fnmatch(tool_name, pattern) for pattern in lpattern)]


def get_transcript_state(path_transcript, lcandidate):
    """解析 transcript，返回 (当前压缩轮次已加载 skill 集合, compact_epoch)。

    遇到 `compact_boundary` 时清空 `sloaded` 并递增轮次；若压缩后 Claude Code 原生通过
    `attachment.type == "invoked_skills"` 重挂了该 skill，则视为已恢复加载。
    """
    if not path_transcript or not path_transcript.is_file() or not lcandidate:
        return set(), 0

    scandidate = set(lcandidate)
    sloaded = set()
    compact_epoch = 0

    try:
        with path_transcript.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"compact_boundary"' in line:
                    try:
                        dict_rec = json.loads(line)
                    except ValueError:
                        dict_rec = {}
                    if isinstance(dict_rec, dict) and dict_rec.get("subtype") == "compact_boundary":
                        compact_epoch += 1
                        sloaded.clear()
                        continue

                if '"invoked_skills"' in line:
                    try:
                        dict_rec = json.loads(line)
                        dict_att = dict_rec.get("attachment") or {}
                        if isinstance(dict_att, dict) and dict_att.get("type") == "invoked_skills":
                            for dict_item in dict_att.get("skills") or []:
                                if isinstance(dict_item, dict):
                                    name = dict_item.get("name")
                                    if name in scandidate:
                                        sloaded.add(name)
                    except ValueError:
                        pass

                for skill in scandidate - sloaded:
                    if f'"skill":"{skill}"' in line or f'"skill": "{skill}"' in line:
                        sloaded.add(skill)
    except OSError:
        return sloaded, compact_epoch

    return sloaded, compact_epoch


def get_installed_skill(lskill, data):
    """只留本机装了的 skill。zcm6 不装 windows-only 的 skill（如 officecli），
    拦下来模型也加载不了，只会白挨一次拦。定不出 home 时不过滤，按旧行为拦。"""
    try:
        path_home = Path.home()
    except RuntimeError:
        return lskill
    lpath_skill_root = [path_home / ".claude" / "skills",
                        Path(data.get("cwd") or ".") / ".claude" / "skills"]
    return [skill for skill in lskill
            if any((path_root / skill).exists() for path_root in lpath_skill_root)]


### ================ main ================

try:
    data = json.load(sys.stdin)
except json.JSONDecodeError:
    sys.exit(0)

lrequired = []
lhit = []          # 给人看的命中原因，形如 "写 batch.py" / "跑 git commit -m …"

dict_gate = get_gate_table(PATH_GATE, "gates")
dict_content_gate = get_gate_table(PATH_GATE, "content_gates")
for path_target in get_write_target(data):
    lskill = get_required_skill(path_target, dict_gate)
    if dict_content_gate:
        text_content = get_write_content_text(data, path_target)
        for skill in get_content_gated_skill(path_target, text_content, dict_content_gate):
            if skill not in lskill:
                lskill.append(skill)
    if lskill:
        lhit.append(f"写 {path_target}")
        lrequired += [skill for skill in lskill if skill not in lrequired]

lcmd_skill = get_command_gated_skill(data, get_gate_table(PATH_GATE, "command_gates"))
if lcmd_skill:
    lhit.append(f"跑 {str((data.get('tool_input') or {}).get('command'))[:40]}")
    lrequired += [skill for skill in lcmd_skill if skill not in lrequired]

ltool_skill = get_tool_gated_skill(data, get_gate_table(PATH_GATE, "tool_gates"))
if ltool_skill:
    lhit.append(f"调 {data.get('tool_name')}")
    lrequired += [skill for skill in ltool_skill if skill not in lrequired]

if not lrequired:
    sys.exit(0)

sloaded, compact_epoch = get_transcript_state(Path(data.get("transcript_path") or ""), lrequired)
lmissing = get_installed_skill([skill for skill in lrequired if skill not in sloaded], data)
if not lmissing:
    sys.exit(0)

# 每个 skill 每轮上下文（压缩后重置）最多拦一次。marker 落在系统临时目录，会话结束不用清理。
path_tmp = Path(os.environ.get("TEMP") or os.environ.get("TMPDIR") or "/tmp")
session = data.get("session_id", "unknown")
lblock = [skill for skill in lmissing
          if not (path_tmp / f"skillgate-{session}-c{compact_epoch}-{skill}").exists()]
if not lblock:
    sys.exit(0)
for skill in lblock:
    (path_tmp / f"skillgate-{session}-c{compact_epoch}-{skill}").write_text("", encoding="utf-8")

print(f"⚠️  {'、'.join(lhit)} 前必须先加载：{', '.join(lblock)}。"
      f"用 Skill 工具加载后重做这次操作。", file=sys.stderr)
sys.exit(2)
### to here
