#!/usr/bin/env python3
"""将 codex-config/agy/ 下的适配资产幂等同步到本机 ~/.gemini/（支持 Windows 与 Linux/zcm6）。

不覆盖用户个人 settings.json（保留 trustedWorkspaces / model / 平台差异），
只同步版本化的 agents、hooks（含复用 claude/hooks/gate.json）、rules、statusline 脚本，
并把 skills-using/root 装成 ~/.gemini/config/skills 的安装副本。

skill 显式开关只有一处：各 skill 的 `agents/openai.yaml` 里 `policy.allow_implicit_invocation: false`。
agy 不认 openai.yaml，认 SKILL.md frontmatter 的 `disable-model-invocation: true`（模型看不到，
用户 `/<name>` 仍可调用），所以只在安装副本里注入，上游 SKILL.md 保持 Codex 要求的 name + description。

Functions:
    fail                   -- 统一错误出口
    warn                   -- 统一警告输出
    check_layout           -- 校验上游仓库资产齐全
    check_skill_target     -- 校验 skills 目标不是软链/Junction（避免写穿到上游）
    copy_lf                -- 拷贝文本文件并强制统一为 LF（防止跨平台 CRLF 污染）
    get_windows_only       -- 读取仅 Windows 可用的 skill 名单
    is_explicit_skill      -- 判断 skill 是否仅显式调用
    generate_agy_skill_md  -- 给 SKILL.md frontmatter 注入 disable-model-invocation
    copy_skill             -- 复制单个 skill 目录到安装副本（显式 skill 注入开关）
    get_agent_files        -- 动态收集 agy/agents/*.md（保排序与非空校验）
    get_rule_files         -- 收集跨平台通用 rules 与当前平台专属 rules
    build_parser           -- 构造 CLI 参数解析器
"""

import argparse
import re
import shutil
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

LSKIP_PART = ["__pycache__", ".git"]
RE_EXPLICIT = re.compile(r"^\s*allow_implicit_invocation:\s*false\b", re.MULTILINE)
KEY_DISABLE = "disable-model-invocation"


def fail(msg):
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def warn(msg):
    print(f"⚠️  {msg}")


def get_agent_files(path_agy):
    """动态扫描 agy/agents/*.md（保排序与非空校验），避免新增 subagent 漏同步。"""
    path_agents = path_agy / "agents"
    if not path_agents.is_dir():
        fail(f"缺少 agents 源目录：{path_agents}")
    lagent = sorted(path_agents.glob("*.md"))
    if not lagent:
        fail(f"agents 源目录为空（未找到 *.md）：{path_agents}")
    return lagent


def check_layout(path_repo_root):
    """校验结构性前提：agy 资产目录、动态扫描的 agents、复用的 gate.json 与 skills 源目录均存在。"""
    path_agy = path_repo_root / "agy"
    path_gate = path_repo_root / "claude" / "hooks" / "gate.json"
    path_skill_src = path_repo_root / "skills-using" / "root"
    lagent = get_agent_files(path_agy)
    lrequired = [
        path_agy / "hooks" / "require_skill_agy.py",
        path_agy / "hooks" / "restore_compacted_context_agy.py",
        path_agy / "hooks" / "guard_empty_stop_agy.py",
        path_agy / "statusline" / "agy_statusline.py",
        path_gate,
    ] + lagent
    for path_item in lrequired:
        if not path_item.is_file():
            fail(f"缺少上游文件：{path_item}")
    if not path_skill_src.is_dir():
        fail(f"缺少 skills 源目录：{path_skill_src}")
    return path_agy, path_gate, path_skill_src, lagent


def check_skill_target(path_skill_dst):
    """旧版本把 skills 软链/Junction 到上游；往里写会直接改上游，必须先由用户手动解除。"""
    if path_skill_dst.is_symlink() or (path_skill_dst.exists() and path_skill_dst.resolve() != path_skill_dst.absolute()):
        fail(
            f"{path_skill_dst} 是软链或 Junction（指向 {path_skill_dst.resolve()}）。"
            "请先只删除这个链接本身（Windows: `cmd /c rmdir <路径>`，不带 /s；Linux: `rm <路径>`），再重跑。"
        )
    return path_skill_dst


def copy_lf(path_src, path_dst, dry_run=False):
    """以 UTF-8 + LF 写入目标文件，保持跨平台（Windows/Linux）一致。"""
    if dry_run:
        print(f"  [dry_run] 同步 {path_src} → {path_dst}")
        return
    path_dst.parent.mkdir(parents=True, exist_ok=True)
    text = path_src.read_text(encoding="utf-8").replace("\r\n", "\n")
    # 用 open(..., newline="\n") 兼容 Python 3.9（Path.write_text 的 newline 参数 3.10+ 才支持）
    with path_dst.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print(f"✅ 同步 {path_dst}")


def get_windows_only(path_repo_root):
    """非 Windows 上跳过的 skill 名单，与 pei_ai_univ_reinstall 共用 skills-using/windows-only.txt。"""
    if sys.platform.startswith("win"):
        return set()
    path_list = path_repo_root / "skills-using" / "windows-only.txt"
    if not path_list.is_file():
        return set()
    lline = path_list.read_text(encoding="utf-8").splitlines()
    return {line.strip() for line in lline if line.strip() and not line.startswith("#")}


def is_explicit_skill(path_skill):
    path_yaml = path_skill / "agents" / "openai.yaml"
    return path_yaml.is_file() and bool(RE_EXPLICIT.search(path_yaml.read_text(encoding="utf-8")))


def generate_agy_skill_md(text):
    """在 frontmatter 末尾插入 `disable-model-invocation: true`；已有该键或没有 frontmatter 时原样返回。"""
    eol = "\r\n" if "\r\n" in text else "\n"
    lline = text.split(eol)
    if not lline or lline[0].strip() != "---":
        return text
    for idx in range(1, len(lline)):
        if lline[idx].strip() == "---":
            if any(line.startswith(KEY_DISABLE + ":") for line in lline[1:idx]):
                return text
            return eol.join(lline[:idx] + [KEY_DISABLE + ": true"] + lline[idx:])
    return text


def copy_skill(path_skill, path_skill_dst, explicit, dry_run=False):
    """整目录覆盖复制；显式 skill 的 SKILL.md 注入开关。不删目标里多出的文件。"""
    if dry_run:
        print(f"  [dry_run] skill {path_skill.name}{'（显式）' if explicit else ''} → {path_skill_dst}")
        return
    for path_src in path_skill.rglob("*"):
        if not path_src.is_file() or any(part in LSKIP_PART for part in path_src.parts):
            continue
        path_dst = path_skill_dst / path_src.relative_to(path_skill)
        path_dst.parent.mkdir(parents=True, exist_ok=True)
        if explicit and path_src.relative_to(path_skill).as_posix() == "SKILL.md":
            text = path_src.read_bytes().decode("utf-8")
            path_dst.write_bytes(generate_agy_skill_md(text).encode("utf-8"))
        else:
            shutil.copy2(path_src, path_dst)
    print(f"✅ skill {path_skill.name}{'（显式，已注入 ' + KEY_DISABLE + '）' if explicit else ''}")


def get_rule_files(path_agy):
    """收集跨平台通用 rules 与当前平台专属 rules（windows/、mac/ 或 zcm6/）。"""
    path_rules = path_agy / "rules"
    if sys.platform.startswith("win"):
        platform_dir = "windows"
    elif sys.platform == "darwin" and (path_rules / "mac").is_dir():
        platform_dir = "mac"
    else:
        platform_dir = "zcm6"
    lrule = sorted(path_rules.glob("*.md"))
    if (path_rules / platform_dir).is_dir():
        lrule += sorted((path_rules / platform_dir).glob("*.md"))
    return lrule


def build_parser():
    parser = argparse.ArgumentParser(description="幂等同步 codex-config/agy 资产到 ~/.gemini")
    parser.add_argument(
        "-repo_root",
        default=str(Path(__file__).resolve().parents[1]),
        help="codex-config 仓库根目录",
    )
    parser.add_argument(
        "-gemini_dir",
        default=str(Path.home() / ".gemini"),
        help="目标 ~/.gemini 目录",
    )
    parser.add_argument("-dry_run", action="store_true", help="只预览不写入")
    return parser


### ================ check ================
args = build_parser().parse_args()
path_repo_root = Path(args.repo_root).resolve()
path_gemini = Path(args.gemini_dir).resolve()
path_agy, path_gate, path_skill_src, lagent = check_layout(path_repo_root)
path_skill_dst = check_skill_target(path_gemini / "config" / "skills")
### to here

### ================ prepare ================
lcopy_pair = [
    (path_agy / "hooks" / "require_skill_agy.py", path_gemini / "config" / "hooks" / "require_skill_agy.py"),
    (path_agy / "hooks" / "restore_compacted_context_agy.py", path_gemini / "config" / "hooks" / "restore_compacted_context_agy.py"),
    (path_agy / "hooks" / "guard_empty_stop_agy.py", path_gemini / "config" / "hooks" / "guard_empty_stop_agy.py"),
    (path_gate, path_gemini / "config" / "hooks" / "gate.json"),
    (path_agy / "statusline" / "agy_statusline.py", path_gemini / "antigravity-cli" / "agy_statusline.py"),
] + [
    (path_agent, path_gemini / "config" / "agents" / path_agent.name)
    for path_agent in lagent
] + [
    (path_rule, path_gemini / "config" / "rules" / path_rule.name)
    for path_rule in get_rule_files(path_agy)
]
swindows_only = get_windows_only(path_repo_root)
lskill = sorted(p.parent for p in path_skill_src.glob("*/SKILL.md"))
### to here

### ================ main ================
print("================ 📊 同步 codex-config/agy 资产")
print(f"📁 仓库根 : {path_repo_root}")
print(f"📁 目标   : {path_gemini}")
for path_src, path_dst in lcopy_pair:
    copy_lf(path_src, path_dst, dry_run=args.dry_run)

print("================ 📁 安装 skills 副本")
nexplicit = 0
for path_skill in lskill:
    if path_skill.name in swindows_only:
        warn(f"跳过 {path_skill.name}（仅 Windows，见 skills-using/windows-only.txt）")
        continue
    explicit = is_explicit_skill(path_skill)
    nexplicit += explicit
    copy_skill(path_skill, path_skill_dst / path_skill.name, explicit, dry_run=args.dry_run)

# shortcut: 上游删掉的 skill / rule 不自动删安装副本（避免脚本批量删除），只输出只读告警清单。
if path_skill_dst.is_dir():
    sinstalled = {p.name for p in path_skill_dst.iterdir() if p.is_dir()}
    for name in sorted(sinstalled - {p.name for p in lskill}):
        warn(f"孤儿 skill 残留：{path_skill_dst / name} 在上游已不存在，如不需要请手动删除")

path_rules_dst = path_gemini / "config" / "rules"
if path_rules_dst.is_dir():
    sexpected_rules = {path_rule.name for path_rule in get_rule_files(path_agy)}
    sinstalled_rules = {p.name for p in path_rules_dst.glob("*.md") if p.is_file()}
    for name in sorted(sinstalled_rules - sexpected_rules):
        warn(f"孤儿 rule 残留：{path_rules_dst / name} 在上游已不存在，如不需要请手动删除")

print(f"🎉 完成：同步 {len(lcopy_pair)} 个文件，安装 {len(lskill) - len(swindows_only & {p.name for p in lskill})} 个 skill（显式 {nexplicit} 个）。")
### to here
