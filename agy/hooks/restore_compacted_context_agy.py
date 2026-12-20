#!/usr/bin/env python3
"""Antigravity (agy) PreInvocation 压缩恢复钩子：压缩后自动全量回灌旧 Skill 与按需项目规则。

设计取舍
--------
* agy 压缩时写入 `type == "CHECKPOINT"` 并清空历史工具输出，不会自动重注入之前读过的
  `SKILL.md` 与 `model_decision` 项目规则；但官方 `PreInvocation` 的
  `injectSteps[].systemMessage` 会持久保留在后续对话历史中直至下一次压缩。
* 每次 `PreInvocation` 仅在 `compact_epoch > 0` 且当前轮次尚未恢复时触发一次：
  扫描 `transcript.jsonl` 汇总之前全部轮次加载过的运行时 `SKILL.md`（含 `USER_INPUT` 中
  显式 `/<skill>`）及非 `always_on` 的 `.agents/rules/*.md` / `.claude/rules/*.md`，
  从磁盘读取最新原文一次性持久注回上下文，同时覆盖纯对话回合与工具调用回合。
* 只抓运行时 skill 目录（跳过 `skills-using/` 等上游源码编辑路径），并解析项目规则
  frontmatter 跳过 `trigger: always_on`（宿主已在 `<user_rules>` 常驻注入，避免双份重复）。
* 双重防重：同时检查临时目录 marker JSON 与 transcript 中最新 `CHECKPOINT` 之后的
  `<!-- agy-compact-restore:c{epoch} -->` 标记，防止重启清临时目录后重复注入。
* marker JSON 与注入头部中的 `<!-- agy-compact-restored-skills: ... -->` 供
  `require_skill_agy.py` 协同识别已回灌 skill，避免刚灌完原文又被 PreToolUse 重复拦截。
* 全入口 fail-open：任何文件或 JSON 异常一律静默放行（空 stdout + exit 0），绝不锁死会话。

Functions:
    unwrap_quoted_path           -- 解包 agy transcript.jsonl 中被二次 JSON 引号转义的 Path
    normalize_key                -- 生成跨平台去重键（Windows 盘符与大小写归一）
    is_runtime_skill_path        -- 判断路径是否属于运行时加载的 SKILL.md
    get_skill_name               -- 从 SKILL.md 路径提取 skill 名称
    is_ondemand_project_rule     -- 判断路径是否属于项目级 .agents/rules 或 .claude/rules
    is_always_on_rule_file       -- 检查规则文件 frontmatter 是否声明 trigger: always_on
    get_installed_skill_path     -- 按 skill 名定位本机已安装的 SKILL.md 路径
    get_compaction_restore_state -- 解析 transcript.jsonl 汇总压缩轮次、历史加载项与防重状态
    read_capped_text             -- 读取磁盘文件最新原文并按单文件字节上限截断
    build_restore_message        -- 拼装带机读标记的压缩恢复持久 systemMessage
    check_pre_invocation         -- 评估单次 PreInvocation 事件并返回 stdout JSON dict
"""

import json
import os
import re
import sys
from pathlib import Path

sys.stdin.reconfigure(encoding="utf-8", errors="replace")
sys.stdout.reconfigure(encoding="utf-8", errors="replace", newline="\n")

LREAD_TOOL = ["read_file", "view_file"]
LRUN_SKILL_ANCHOR = [
    "/.gemini/config/skills/",
    "/.gemini/antigravity/builtin/skills/",
    "/.gemini/antigravity-cli/skills/",
    "/.gemini/skills/",
    "/.gemini/config/plugins/",
    "/.agents/skills/",
]
LRUN_RULE_ANCHOR = [
    "/.agents/rules/",
    "/.claude/rules/",
]

MARKER_EPOCH_PREFIX = "<!-- agy-compact-restore:c"
MARKER_SKILLS_PREFIX = "<!-- agy-compact-restored-skills:"
RE_EPOCH_TAG = re.compile(r"<!--\s*agy-compact-restore:c(\d+)\s*-->")
RE_ALWAYS_ON = re.compile(r"^\s*trigger\s*:\s*always_on\b", re.IGNORECASE | re.MULTILINE)
RE_SLASH_SKILL = re.compile(r"(?:^|\s)/([a-zA-Z0-9][a-zA-Z0-9_-]{1,63})(?=\s|$)")

MAX_FILE_BYTES = 40960
MAX_TOTAL_BYTES = 180000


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


def normalize_key(norm_path):
    """生成路径去重键：统一斜杠，Windows 风格路径忽略大小写。"""
    clean = str(norm_path or "").replace("\\", "/")
    if sys.platform.startswith("win") or (len(clean) >= 2 and clean[1] == ":"):
        return clean.lower()
    return clean


def is_runtime_skill_path(norm_path):
    """判断路径是否为运行时加载的 SKILL.md（排除仓库源码 skills-using/ 编辑）。"""
    low_path = "/" + norm_path.lstrip("/").lower()
    if not low_path.endswith("/skill.md"):
        return False
    return any(anchor in low_path for anchor in LRUN_SKILL_ANCHOR)


def get_skill_name(norm_path):
    """从 .../skills/<name>/SKILL.md 中提取 <name>。"""
    lpart = [p for p in norm_path.replace("\\", "/").split("/") if p]
    if len(lpart) >= 2 and lpart[-1].lower() == "skill.md":
        return lpart[-2]
    return ""


def is_ondemand_project_rule(norm_path):
    """判断路径是否为工作区级 .agents/rules/*.md 或 .claude/rules/*.md。"""
    low_path = "/" + norm_path.lstrip("/").lower()
    if not low_path.endswith(".md"):
        return False
    return any(anchor in low_path for anchor in LRUN_RULE_ANCHOR)


def is_always_on_rule_file(path_file):
    """检查规则文件 frontmatter 是否为 trigger: always_on（此类由宿主常驻注入，勿重复）。"""
    try:
        with path_file.open("r", encoding="utf-8", errors="replace") as fh:
            head = fh.read(1500)
    except OSError:
        return False
    lline = head.splitlines()
    if not lline or lline[0].strip() != "---":
        return False
    lfront = []
    for line in lline[1:]:
        if line.strip() == "---":
            break
        lfront.append(line)
    else:
        return False
    return bool(RE_ALWAYS_ON.search("\n".join(lfront)))


def get_installed_skill_path(skill, dict_payload, lpath_skill_root=None):
    """按 skill 名在本机 agy 安装根目录解析真实 SKILL.md 路径。"""
    if lpath_skill_root is None:
        try:
            path_home = Path.home()
        except RuntimeError:
            return None
        path_cwd = Path(dict_payload.get("cwd") or ".")
        lpath_skill_root = [
            path_cwd / ".agents" / "skills",
            path_home / ".gemini" / "config" / "skills",
            path_home / ".gemini" / "antigravity" / "builtin" / "skills",
            path_home / ".gemini" / "antigravity-cli" / "skills",
            path_home / ".gemini" / "skills",
            path_home / ".agents" / "skills",
        ]
    for path_root in lpath_skill_root:
        path_md = path_root / skill / "SKILL.md"
        if path_md.is_file():
            return str(path_md).replace("\\", "/")
    return None


def get_compaction_restore_state(path_transcript, dict_payload, lpath_skill_root=None):
    """扫 transcript.jsonl，返回 (compact_epoch, lpre_item, scurrent_key, srestored_epoch)。

    lpre_item 每项为 (kind, label, norm_path)，包含最后一次 CHECKPOINT 之前加载过的
    全部运行时 skill 与项目规则（按首次加载顺序去重）。
    """
    if not path_transcript or not path_transcript.is_file():
        return 0, [], set(), set()

    compact_epoch = 0
    lall_pre = []
    sseen_pre = set()
    lcur_epoch = []
    scur_key = set()
    srestored_epoch = set()

    def record_item(kind, label, norm_path):
        key = normalize_key(norm_path)
        if key not in scur_key:
            scur_key.add(key)
            lcur_epoch.append((kind, label, norm_path))

    try:
        with path_transcript.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                low_line = line.lower()
                if (
                    "skill.md" not in low_line
                    and "rules" not in low_line
                    and '"user_input"' not in low_line
                    and '"checkpoint"' not in low_line
                    and "agy-compact-restore:c" not in low_line
                ):
                    continue

                try:
                    dict_rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(dict_rec, dict):
                    continue

                rec_type = dict_rec.get("type")
                if rec_type not in ("USER_INPUT", "PLANNER_RESPONSE", "CHECKPOINT") and MARKER_EPOCH_PREFIX in line:
                    for match in RE_EPOCH_TAG.finditer(line):
                        try:
                            srestored_epoch.add(int(match.group(1)))
                        except ValueError:
                            pass

                if rec_type == "CHECKPOINT":
                    for item in lcur_epoch:
                        key = normalize_key(item[2])
                        if key not in sseen_pre:
                            sseen_pre.add(key)
                            lall_pre.append(item)
                    lcur_epoch = []
                    scur_key = set()
                    compact_epoch += 1
                    continue

                if rec_type == "PLANNER_RESPONSE":
                    for dict_tc in dict_rec.get("tool_calls") or []:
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
                        if is_runtime_skill_path(norm_path):
                            record_item("skill", get_skill_name(norm_path), norm_path)
                        elif is_ondemand_project_rule(norm_path):
                            record_item("rule", Path(norm_path).name, norm_path)

                elif rec_type == "USER_INPUT":
                    content = str(dict_rec.get("content") or "")
                    for match in RE_SLASH_SKILL.finditer(content):
                        skill = match.group(1)
                        skill_path = get_installed_skill_path(skill, dict_payload, lpath_skill_root=lpath_skill_root)
                        if skill_path:
                            record_item("skill", skill, skill_path)
    except OSError:
        return compact_epoch, lall_pre, scur_key, srestored_epoch

    return compact_epoch, lall_pre, scur_key, srestored_epoch


def read_capped_text(path_file, max_bytes):
    """读取文件 UTF-8 文本，超过 max_bytes 时按字符安全截断并附提示。"""
    try:
        raw = path_file.read_bytes()
    except OSError:
        return None
    truncated = len(raw) > max_bytes
    text = raw[:max_bytes].decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
    if truncated:
        text += f"\n\n... [已按单文件 {max_bytes // 1024} KB 上限截断，若需末尾细则请对 {path_file.as_posix()} 调用 read_file]"
    return text


def build_restore_message(compact_epoch, lloaded_item, loverflow_item):
    """拼装压缩后一次持久注入的 systemMessage 正文。"""
    lskill_name = [dict_it["label"] for dict_it in lloaded_item if dict_it["kind"] == "skill"]
    lrule_name = [dict_it["label"] for dict_it in lloaded_item if dict_it["kind"] == "rule"]

    lheader = [
        f"{MARKER_EPOCH_PREFIX}{compact_epoch} -->",
        f"{MARKER_SKILLS_PREFIX} {', '.join(lskill_name)} -->",
        f"[压缩恢复硬回灌 · 第 {compact_epoch} 次压缩] 以下为压缩前本会话加载过的全部业务 Skill（{len(lskill_name)} 份）与按需项目规则（{len(lrule_name)} 份）的磁盘最新原文，已持久注入当前上下文，请直接严格遵守（无需对以下已内联文件重复调用 read_file）：",
    ]
    if loverflow_item:
        loverflow_path = [item[2] for item in loverflow_item]
        lheader.append(
            f"⚠️ 以下 {len(loverflow_path)} 份文件超出总回灌预算上限，如当前任务涉及请立即用 read_file 补读："
            + "、".join(loverflow_path)
        )

    lsection = ["\n".join(lheader)]
    total = len(lloaded_item)
    for idx, dict_it in enumerate(lloaded_item, 1):
        tag = "Skill" if dict_it["kind"] == "skill" else "ProjectRule"
        lsection.append(
            f"=== [{idx}/{total}] {tag}: {dict_it['label']} ({dict_it['path']}) ===\n{dict_it['content']}"
        )
    return "\n\n".join(lsection)


def check_pre_invocation(
    dict_payload,
    path_marker_dir=None,
    lpath_skill_root=None,
    max_file_bytes=MAX_FILE_BYTES,
    max_total_bytes=MAX_TOTAL_BYTES,
):
    """评估单次 PreInvocation 事件，返回应写到 stdout 的 JSON dict（空 dict 表示无动作）。"""
    if not isinstance(dict_payload, dict):
        return {}

    raw_transcript = str(dict_payload.get("transcriptPath") or "").strip()
    if not raw_transcript:
        return {}
    path_transcript = Path(raw_transcript)

    compact_epoch, lpre_item, scur_key, srestored_epoch = get_compaction_restore_state(
        path_transcript,
        dict_payload,
        lpath_skill_root=lpath_skill_root,
    )
    if compact_epoch <= 0 or compact_epoch in srestored_epoch:
        return {}

    if path_marker_dir is None:
        path_marker_dir = Path(os.environ.get("TEMP") or os.environ.get("TMPDIR") or "/tmp")
    conv_id = str(dict_payload.get("conversationId") or "unknown")
    path_marker = path_marker_dir / f"agy-compact-restore-{conv_id}-c{compact_epoch}.json"
    if path_marker.exists():
        return {}

    lloaded_item = []
    loverflow_item = []
    used_bytes = 0

    for kind, label, norm_path in lpre_item:
        if normalize_key(norm_path) in scur_key:
            continue
        path_file = Path(norm_path)
        if not path_file.is_file():
            continue
        if kind == "rule" and is_always_on_rule_file(path_file):
            continue

        text = read_capped_text(path_file, max_file_bytes)
        if not text:
            continue

        item_bytes = len(text.encode("utf-8"))
        if used_bytes + item_bytes > max_total_bytes and lloaded_item:
            loverflow_item.append((kind, label, norm_path))
            continue

        used_bytes += item_bytes
        lloaded_item.append({
            "kind": kind,
            "label": label,
            "path": norm_path,
            "content": text,
        })

    lrestored_skill = [dict_it["label"] for dict_it in lloaded_item if dict_it["kind"] == "skill"]
    dict_marker = {
        "epoch": compact_epoch,
        "restored_skills": lrestored_skill,
        "restored_paths": [dict_it["path"] for dict_it in lloaded_item],
    }
    try:
        path_marker.write_text(json.dumps(dict_marker, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass

    if not lloaded_item and not loverflow_item:
        return {}

    message = build_restore_message(compact_epoch, lloaded_item, loverflow_item)
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": message,
                }
            }
        ]
    }


### ================ main ================
if __name__ == "__main__":
    try:
        dict_payload = json.load(sys.stdin)
        dict_out = check_pre_invocation(dict_payload)
        if dict_out:
            sys.stdout.write(json.dumps(dict_out, ensure_ascii=False) + "\n")
    except Exception:
        # fail-open：任何意外异常一律放行，绝不锁死用户会话
        sys.exit(0)
### to here
