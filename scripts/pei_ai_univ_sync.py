#!/usr/bin/env python3
"""统一同步 codex-config 到本机或双端（默认 win / macmini；zcm6 停维按需 -hosts zcm6）的 Python 编排脚本。

单机模式（-local）：
  按当前宿主机实际存在的客户端幂等同步：
  - agy   : 调用 agy/install_agy.py + agy/hooks/test_agy_tools.py
  - codex : 纯 Python 镜像拷贝 skills-using/root/ 到 ~/.agents/skills/（按 windows-only.txt 过滤）
  - claude: 将 ~/.claude/skills/<name> 链接到 ~/.agents/skills/<name>（Windows Junction / POSIX 软链），
            调用 claude/hooks/install_hook.py + claude/hooks/test_require_skill.py，
            并同步 claude/agents/*.md 到 ~/.claude/agents/

多端模式（默认 -hosts win macmini，保留 -hosts zcm6 按需手动同步）：
  先校验本机 tracked 工作树干净且已推送 origin/main，再依次在本机与远端主机经非交互 SSH
  执行 git pull --ff-only origin main 与各自的 -local 同步，最后输出多端汇总。

Functions:
    fail / warn               -- 统一错误出口与告警
    get_current_host          -- 根据当前操作系统识别宿主机名
    check_hosts               -- 校验目标主机列表合法
    check_targets             -- 校验目标客户端列表合法（为空时按宿主机自动探测）
    check_repo_layout         -- 校验仓库核心入口齐全
    check_not_upstream_link   -- 防止目标目录软链指回上游仓库导致误写
    get_windows_only          -- 读取非 Windows 跳过的 skill 名单
    get_root_skills           -- 收集当前宿主机应安装的 root skill 列表
    copy_lf                   -- UTF-8 + LF 写入单文件
    copy_skill_dir            -- 幂等拷贝单个 skill 目录（不删除目标多出文件）
    run_checked               -- 执行子进程并在失败时退出
    sync_agy                  -- 同步并自测 Antigravity（~/.gemini）
    sync_codex                -- 同步 Codex/通用 skills 目录（~/.agents/skills）
    link_claude_skill         -- 确保 ~/.claude/skills/<name> 指向 ~/.agents/skills/<name>
    sync_claude               -- 同步并自测 Claude Code（skills/hooks/agents）
    run_local_sync            -- 在当前宿主机执行已选目标的完整同步
    check_local_git_ready     -- 多端编排前校验本机 git 干净且无未推提交
    generate_remote_cmd       -- 构造远端非交互 SSH 同步命令（普通字符串拼接）
    generate_bundle_apply_cmd -- 构造远端接收 stdin bundle 并快进 origin/main 的 SSH 命令
    create_incremental_bundle -- 在本机打包 remote_head..main 的增量 git bundle
    sync_remote_via_bundle    -- 远端 git pull 断网时的 SSH 增量 bundle 自动回退
    run_remote_host           -- 经非交互 SSH 在单台远端主机拉代码并同步
    build_parser              -- 构造 CLI 参数解析器
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

LSKIP_PART = ["__pycache__", ".git"]
LALL_TARGET = ["agy", "codex", "claude"]

# 主机清单集中维护，后续新增机器只需在此补一条记录；默认仅同步活跃双端（zcm6 按需 -hosts zcm6）
LDEFAULT_HOST = ["win", "macmini"]
DICT_HOST = {
    "win": {
        "repo": None,
        "ssh": "win",
        "proxy_env": "",
        "python": "python",
    },
    "zcm6": {
        "repo": "~/mysoft/pei/codex-config",
        "ssh": "zcm6",
        # 非交互 ssh 不加载 ~/.bash_soft_env；大写 HTTPS_PROXY 不能省（git ProxyCommand 只读它）
        "proxy_env": "export http_proxy=http://127.0.0.1:37897 https_proxy=http://127.0.0.1:37897 HTTPS_PROXY=http://127.0.0.1:37897",
        "python": "~/mysoft/env/pyenv/codex/bin/python",
    },
    "macmini": {
        "repo": "~/workspaces/core/codex-config",
        "ssh": "macmini",
        "proxy_env": "",
        # ~/.zshenv 将 ~/.local/bin 排在 /usr/bin 前，python3 命中 uv 托管的 3.12
        "python": "python3",
    },
}


def fail(msg):
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def warn(msg):
    print(f"⚠️  {msg}")


def get_current_host():
    if sys.platform.startswith("win"):
        return "win"
    if sys.platform == "darwin":
        return "macmini"
    return "zcm6"


def check_hosts(lhost):
    lbad = [host for host in lhost if host not in DICT_HOST]
    if lbad:
        fail(f"未知主机：{', '.join(lbad)}（可选：{', '.join(DICT_HOST)}）")
    return list(dict.fromkeys(lhost))


def check_targets(ltarget, path_home):
    """未显式指定 -targets 时按宿主机实际存在的客户端自动探测。"""
    if ltarget:
        lbad = [target for target in ltarget if target not in LALL_TARGET]
        if lbad:
            fail(f"未知客户端目标：{', '.join(lbad)}（可选：{', '.join(LALL_TARGET)}）")
        return list(dict.fromkeys(ltarget))

    ldetected = []
    if (path_home / ".gemini").is_dir():
        ldetected.append("agy")
    if (path_home / ".agents").is_dir() or (path_home / ".codex").is_dir():
        ldetected.append("codex")
    # macmini 仅含 ~/.claude/CLAUDE.md 软链而未安装 Claude Code，用 hooks 目录或 claude 命令判别避免误污染
    if (path_home / ".claude" / "hooks").is_dir() or shutil.which("claude"):
        ldetected.append("claude")
    return ldetected


def check_repo_layout(path_repo_root):
    lrequired = [
        path_repo_root / "agy" / "install_agy.py",
        path_repo_root / "agy" / "hooks" / "test_agy_tools.py",
        path_repo_root / "claude" / "hooks" / "install_hook.py",
        path_repo_root / "claude" / "hooks" / "test_require_skill.py",
        path_repo_root / "skills-using" / "root",
    ]
    for path_item in lrequired:
        if not path_item.exists():
            fail(f"仓库结构不完整，缺少：{path_item}")
    return path_repo_root


def check_not_upstream_link(path_target, path_repo_root):
    """防止目标目录是软链/Junction 且指回上游仓库导致覆写源码。"""
    if not (path_target.exists() or path_target.is_symlink()):
        return path_target
    path_resolved = path_target.resolve()
    try:
        path_resolved.relative_to(path_repo_root.resolve())
        fail(f"{path_target} 指向仓库上游 {path_resolved}，拒绝写入以免污染源码。")
    except ValueError:
        return path_target


def get_windows_only(path_repo_root):
    if sys.platform.startswith("win"):
        return set()
    path_list = path_repo_root / "skills-using" / "windows-only.txt"
    if not path_list.is_file():
        return set()
    lline = path_list.read_text(encoding="utf-8").splitlines()
    return {line.strip() for line in lline if line.strip() and not line.startswith("#")}


def get_root_skills(path_repo_root):
    path_skill_root = path_repo_root / "skills-using" / "root"
    swindows_only = get_windows_only(path_repo_root)
    lskill = []
    for path_md in sorted(path_skill_root.glob("*/SKILL.md")):
        path_skill = path_md.parent
        if path_skill.name in swindows_only:
            continue
        lskill.append(path_skill)
    return lskill


def copy_lf(path_src, path_dst, dry_run=False):
    if dry_run:
        print(f"  [dry_run] 同步 {path_src} → {path_dst}")
        return
    path_dst.parent.mkdir(parents=True, exist_ok=True)
    text = path_src.read_text(encoding="utf-8").replace("\r\n", "\n")
    with path_dst.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print(f"✅ 同步 {path_dst}")


def copy_skill_dir(path_skill, path_dst_skill, dry_run=False):
    """整目录覆盖复制单个 skill；不删目标目录中多出的文件。"""
    if dry_run:
        print(f"  [dry_run] skill {path_skill.name} → {path_dst_skill}")
        return
    for path_src in path_skill.rglob("*"):
        if not path_src.is_file() or any(part in LSKIP_PART for part in path_src.parts):
            continue
        path_dst = path_dst_skill / path_src.relative_to(path_skill)
        path_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path_src, path_dst)


def run_checked(lcmd, cwd=None, label=""):
    dict_env = os.environ.copy()
    dict_env["PYTHONUTF8"] = "1"
    dict_env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(lcmd, cwd=str(cwd) if cwd else None, env=dict_env)
    if proc.returncode != 0:
        fail(f"{label or lcmd[0]} 执行失败（exit={proc.returncode}）")


def sync_agy(path_repo_root, path_home, skip_test=False, dry_run=False):
    print("================ ▶️ 同步 Antigravity (agy)")
    lcmd = [
        sys.executable,
        str(path_repo_root / "agy" / "install_agy.py"),
        "-repo_root", str(path_repo_root),
        "-gemini_dir", str(path_home / ".gemini"),
    ]
    if dry_run:
        lcmd.append("-dry_run")
    run_checked(lcmd, cwd=path_repo_root, label="agy/install_agy.py")
    if not skip_test and not dry_run:
        run_checked(
            [sys.executable, str(path_repo_root / "agy" / "hooks" / "test_agy_tools.py")],
            cwd=path_repo_root,
            label="agy/hooks/test_agy_tools.py",
        )


def sync_codex(path_repo_root, path_home, lskill, dry_run=False):
    print("================ ▶️ 同步 Codex / 通用 skills (~/.agents/skills)")
    path_agents_skills = check_not_upstream_link(path_home / ".agents" / "skills", path_repo_root)
    for path_skill in lskill:
        path_dst = check_not_upstream_link(path_agents_skills / path_skill.name, path_repo_root)
        copy_skill_dir(path_skill, path_dst, dry_run=dry_run)
    prefix = "[dry_run] 计划同步" if dry_run else "✅ 已同步"
    print(f"{prefix} {len(lskill)} 个 root skill → {path_agents_skills}")

    # 只读告警：检测 ~/.agents/skills 中上游已移除的 p-* 受管孤儿 skill（不误报第三方，严守删除红线不自动删）
    if path_agents_skills.is_dir():
        sexpected_names = {p.name for p in lskill}
        lorphan = sorted(
            p.name
            for p in path_agents_skills.iterdir()
            if p.is_dir() and p.name.startswith("p-") and p.name not in sexpected_names
        )
        if lorphan:
            warn(
                f"检测到 {path_agents_skills} 存在上游已移除的孤儿 p-* skill（请按需手动清理）："
                + ", ".join(lorphan)
            )

    # 新版 Codex 统一读 ~/.agents/skills；若旧目录 ~/.codex/skills 存在同名手工副本则告警防静默漂移
    path_legacy_codex = path_home / ".codex" / "skills"
    if path_legacy_codex.is_dir():
        lshadow = [
            path_skill.name
            for path_skill in lskill
            if (path_legacy_codex / path_skill.name).exists()
        ]
        if lshadow:
            warn(
                f"检测到 {path_legacy_codex} 存在同名历史副本（不会随本脚本更新，可能遮蔽 ~/.agents/skills）："
                + ", ".join(lshadow)
            )

    check_codex_hooks_health(path_home)


def check_codex_hooks_health(path_home):
    """只读巡检 ~/.codex/hooks.json 的 Orca 孤儿钩子残留与 deja 钩子 untrusted 状态。"""
    path_hooks = path_home / ".codex" / "hooks.json"
    if not path_hooks.is_file():
        return
    try:
        dict_hooks = json.loads(path_hooks.read_text(encoding="utf-8")).get("hooks", {})
    except Exception as exc:
        warn(f"解析 {path_hooks} 失败：{exc}")
        return

    lorca_events = []
    ldeja_slots = []
    for ev_name, lmatcher_group in dict_hooks.items():
        if not isinstance(lmatcher_group, list):
            continue
        snake_ev = re.sub(r"(?<!^)(?=[A-Z])", "_", ev_name).lower()
        for idx_g, dict_g in enumerate(lmatcher_group):
            lhook_item = dict_g.get("hooks", []) if isinstance(dict_g, dict) else []
            for idx_h, dict_h in enumerate(lhook_item):
                cmd_s = str(dict_h.get("command", "")) if isinstance(dict_h, dict) else ""
                low = cmd_s.lower()
                if "codex-hook.cmd" in low or ".orca/agent-hooks" in low or ".orca\\agent-hooks" in low:
                    lorca_events.append(f"{ev_name}[{idx_g}]")
                if "deja" in low:
                    ldeja_slots.append(f"{snake_ev}:{idx_g}:{idx_h}")

    if lorca_events:
        warn(
            f"检测到 {path_hooks} 存在 {len(lorca_events)} 条 Orca 残留 codex-hook.cmd"
            f"（{', '.join(lorca_events[:5])}{'…' if len(lorca_events) > 5 else ''}），请清理并确认已关闭 Orca agentStatusHooksEnabled"
        )

    if ldeja_slots:
        path_cfg = path_home / ".codex" / "config.toml"
        cfg_txt = path_cfg.read_text(encoding="utf-8", errors="ignore") if path_cfg.is_file() else ""
        luntrusted = [slot for slot in ldeja_slots if f"hooks.json:{slot}" not in cfg_txt]
        if luntrusted:
            warn(
                f"检测到 {path_hooks} 中 {len(luntrusted)}/{len(ldeja_slots)} 条 deja 钩子在 config.toml 未信任（untrusted）："
                + ", ".join(luntrusted)
                + "；请打开 Codex 运行 /hooks 批准生效"
            )


def link_claude_skill(path_skill, path_agents_skills, path_claude_skills, dry_run=False):
    """确保 ~/.claude/skills/<name> 指向 ~/.agents/skills/<name>（Windows 用 Junction，POSIX 用相对软链）。"""
    path_target = path_agents_skills / path_skill.name
    path_link = path_claude_skills / path_skill.name

    # 已存在且已指向目标：保持原状不重复重建；若为指向别处或悬空的软链则只告警不强删
    if path_link.is_symlink() or path_link.exists():
        if path_target.exists() and path_link.resolve() == path_target.resolve():
            return "linked"
        if path_link.is_symlink():
            warn(f"跳过已存在的非标准软链：{path_link} → {path_link.resolve()}")
            return "skipped"
        if path_link.is_dir():
            copy_skill_dir(path_skill, path_link, dry_run=dry_run)
            return "copied"

    if dry_run:
        print(f"  [dry_run] 链接 {path_link} → {path_target}")
        return "created"

    path_claude_skills.mkdir(parents=True, exist_ok=True)
    if not path_target.is_dir():
        copy_skill_dir(path_skill, path_link, dry_run=False)
        return "copied"

    if sys.platform.startswith("win"):
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(path_link), str(path_target)],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            return "created"
        warn(f"mklink /J 创建失败（{path_link.name}），回退为目录拷贝")
        copy_skill_dir(path_skill, path_link, dry_run=False)
        return "copied"

    os.symlink(str(Path("..") / ".." / ".agents" / "skills" / path_skill.name), str(path_link))
    return "created"


def sync_claude(path_repo_root, path_home, lskill, skip_test=False, dry_run=False):
    print("================ ▶️ 同步 Claude Code (~/.claude)")
    path_agents_skills = path_home / ".agents" / "skills"
    path_claude_dir = path_home / ".claude"
    path_claude_skills = check_not_upstream_link(path_claude_dir / "skills", path_repo_root)

    dict_stat = {"linked": 0, "created": 0, "copied": 0, "skipped": 0}
    for path_skill in lskill:
        kind = link_claude_skill(path_skill, path_agents_skills, path_claude_skills, dry_run=dry_run)
        dict_stat[kind] += 1
    print(
        f"✅ Claude skills：复用链接 {dict_stat['linked']}，"
        f"新建链接 {dict_stat['created']}，目录拷贝 {dict_stat['copied']}，跳过 {dict_stat['skipped']}"
    )

    # 只读告警：检测 ~/.claude/skills 中上游已移除的 p-* 受管孤儿 skill（只告警不自动删除）
    if path_claude_skills.is_dir():
        sexpected_names = {p.name for p in lskill}
        lorphan_cl = sorted(
            p.name
            for p in path_claude_skills.iterdir()
            if (p.is_dir() or p.is_symlink()) and p.name.startswith("p-") and p.name not in sexpected_names
        )
        if lorphan_cl:
            warn(
                f"检测到 {path_claude_skills} 存在上游已移除的孤儿 p-* skill（请按需手动清理）："
                + ", ".join(lorphan_cl)
            )

    # 同步 hooks 与 settings.json（沿用 install_hook.py，保持单一真源）
    lhook_cmd = [
        sys.executable,
        str(path_repo_root / "claude" / "hooks" / "install_hook.py"),
        "-global",
        "-repo_root", str(path_repo_root),
        "-config_dir", str(path_claude_dir),
    ]
    if dry_run:
        lhook_cmd.append("-dry_run")
    run_checked(lhook_cmd, cwd=path_repo_root, label="claude/hooks/install_hook.py")

    # 同步用户级 subagents（填补原先 README 要求手动复制的缺口）
    path_agent_src = path_repo_root / "claude" / "agents"
    if path_agent_src.is_dir():
        for path_md in sorted(path_agent_src.glob("*.md")):
            copy_lf(path_md, path_claude_dir / "agents" / path_md.name, dry_run=dry_run)

    if not skip_test and not dry_run:
        run_checked(
            [sys.executable, str(path_repo_root / "claude" / "hooks" / "test_require_skill.py")],
            cwd=path_repo_root,
            label="claude/hooks/test_require_skill.py",
        )


def run_local_sync(path_repo_root, path_home, ltarget, skip_test=False, dry_run=False):
    print(f"📍 本机同步 | 解释器: {sys.executable}")
    print(f"📁 仓库根  : {path_repo_root}")
    print(f"📁 Home    : {path_home}")
    print(f"🎯 目标    : {', '.join(ltarget) or '（未检测到已安装客户端）'}")

    if not ltarget:
        warn("未检测到 agy / codex / claude 目录，未执行任何操作。")
        return

    lskill = get_root_skills(path_repo_root)
    if "agy" in ltarget:
        sync_agy(path_repo_root, path_home, skip_test=skip_test, dry_run=dry_run)
    if "codex" in ltarget:
        sync_codex(path_repo_root, path_home, lskill, dry_run=dry_run)
    if "claude" in ltarget:
        sync_claude(path_repo_root, path_home, lskill, skip_test=skip_test, dry_run=dry_run)


def get_git_head(path_repo_root):
    proc = subprocess.run(
        ["git", "-C", str(path_repo_root), "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip() if proc.returncode == 0 else "unknown"


def check_local_git_ready(path_repo_root):
    """多端编排前确认本机无未 push 提交；本机若有其他未提交改动则清晰告警（兼容并行会话）。"""
    p_st = subprocess.run(
        ["git", "-C", str(path_repo_root), "status", "--short", "-uno"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    ldirty = [line.strip() for line in p_st.stdout.splitlines() if line.strip()]
    if ldirty:
        warn("本机存在未提交 tracked 改动（不会同步到远端）：" + "; ".join(ldirty))

    p_cnt = subprocess.run(
        ["git", "-C", str(path_repo_root), "rev-list", "--left-right", "--count", "HEAD...origin/main"],
        capture_output=True,
        text=True,
    )
    if p_cnt.returncode != 0:
        fail(f"无法核对 HEAD 与 origin/main 关系：{p_cnt.stderr.strip()}")
    lahead_behind = p_cnt.stdout.strip().split()
    ahead = int(lahead_behind[0])
    behind = int(lahead_behind[1])
    if ahead > 0:
        fail(f"本机尚有 {ahead} 个提交未 push 到 origin/main，远端拉不到最新代码；请先 git push（或传 -skip_git）。")
    if behind > 0:
        warn(f"本机落后 origin/main {behind} 个提交，将先尝试 git pull --ff-only origin main。")
        run_checked(
            ["git", "-C", str(path_repo_root), "pull", "--ff-only", "origin", "main"],
            label="git pull --ff-only origin main",
        )


def generate_remote_cmd(dict_cfg, ltarget, skip_git=False, skip_test=False, dry_run=False):
    """构造远端非交互 SSH 单条同步命令（遵守 p-code-style：普通字符串拼接，不用 f-string）。"""
    # CentOS 7 非交互 SSH 默认 C/ASCII locale，显式开启 PYTHONUTF8 避免子脚本输出 emoji/中文报编码错
    lpart = [
        "set -e",
        "export PYTHONUTF8=1 PYTHONIOENCODING=utf-8",
        "cd " + str(dict_cfg["repo"]),
    ]
    if dict_cfg.get("proxy_env"):
        lpart.append(str(dict_cfg["proxy_env"]))
    if not skip_git:
        # 远端有未提交 tracked 改动时立刻退出，绝不覆盖陌生改动
        lpart.append("git diff --quiet && git diff --cached --quiet || (echo REMOTE_REPO_DIRTY >&2; exit 1)")
        if dry_run:
            lpart.append("git fetch origin && git status -sb")
        else:
            lpart.append("git pull --ff-only origin main || (echo REMOTE_PULL_FAILED >&2; exit 1)")

    lpy_cmd = [str(dict_cfg["python"]), "scripts/pei_ai_univ_sync.py", "-local"]
    if ltarget:
        lpy_cmd.append("-targets")
        lpy_cmd.extend(ltarget)
    if skip_test:
        lpy_cmd.append("-skip_test")
    if dry_run:
        lpy_cmd.append("-dry_run")
    lpart.append(" ".join(lpy_cmd))
    lpart.append("echo SYNC_HEAD=$(git rev-parse --short HEAD)")
    return "; ".join(lpart)


def generate_bundle_apply_cmd(dict_cfg, ltarget, skip_test=False):
    """构造远端从 stdin 接收 bundle、快进 origin/main 与 main 并跑 -local 同步的命令。"""
    lpy_cmd = [str(dict_cfg["python"]), "scripts/pei_ai_univ_sync.py", "-local"]
    if ltarget:
        lpy_cmd.append("-targets")
        lpy_cmd.extend(ltarget)
    if skip_test:
        lpy_cmd.append("-skip_test")
    # cat 消费完 stdin 后给 Python 接 /dev/null，避免子进程误读已关闭的管道；
    # 模板用末尾 XXXXXX 兼容 macOS BSD mktemp 与 Linux GNU mktemp
    lpart = [
        "set -e",
        "export PYTHONUTF8=1 PYTHONIOENCODING=utf-8",
        "cd " + str(dict_cfg["repo"]),
        "git diff --quiet && git diff --cached --quiet || (echo REMOTE_REPO_DIRTY >&2; exit 1)",
        "tmp_bundle=$(mktemp /tmp/codex-sync.XXXXXX)",
        "trap 'rm -f $tmp_bundle' EXIT",
        "cat > $tmp_bundle",
        "git fetch $tmp_bundle refs/heads/main:refs/remotes/origin/main",
        "git merge --ff-only origin/main",
        " ".join(lpy_cmd) + " </dev/null",
        "echo SYNC_HEAD=$(git rev-parse --short HEAD)",
    ]
    return "; ".join(lpart)


def create_incremental_bundle(path_repo_root, remote_head):
    """生成发往远端的 git bundle 字节流；remote_head 已等于本机 main 时返回 None。"""
    p_local = subprocess.run(
        ["git", "-C", str(path_repo_root), "rev-parse", "refs/heads/main"],
        capture_output=True,
        text=True,
    )
    if p_local.returncode != 0:
        fail(f"无法读取本机 main 提交哈希：{p_local.stderr.strip()}")
    local_head = p_local.stdout.strip()
    if remote_head == local_head:
        return None

    # 校验远端 HEAD 是本机 main 的祖先，避免静默覆盖已分叉的远端历史
    p_anc = subprocess.run(
        ["git", "-C", str(path_repo_root), "merge-base", "--is-ancestor", remote_head, "refs/heads/main"],
        capture_output=True,
        text=True,
    )
    if p_anc.returncode == 0:
        rev_spec = remote_head + "..refs/heads/main"
    else:
        fail(f"远端提交 {remote_head[:8]} 不是本机 main（{local_head[:8]}）的祖先，拒绝 bundle 回退，请人工核对分叉。")

    with tempfile.TemporaryDirectory(prefix="codex-bundle-") as tmp:
        path_bundle = Path(tmp) / "sync.bundle"
        p_mk = subprocess.run(
            ["git", "-C", str(path_repo_root), "bundle", "create", str(path_bundle), rev_spec],
            capture_output=True,
            text=True,
        )
        if p_mk.returncode != 0:
            fail(f"生成增量 git bundle 失败：{p_mk.stderr.strip()}")
        return path_bundle.read_bytes()


def print_filtered_stderr(text_stderr):
    """过滤 OpenSSH 后量子密钥告警噪声，保留真实报错输出。"""
    if not text_stderr:
        return
    for line in text_stderr.splitlines():
        if "post-quantum key exchange" in line or "store now, decrypt later" in line or "openssh.com/pq.html" in line:
            continue
        print(line, file=sys.stderr)


def parse_sync_head(text_stdout):
    head = "unknown"
    for line in text_stdout.splitlines():
        if line.startswith("SYNC_HEAD="):
            head = line.split("=", 1)[1].strip()
    return head


def sync_remote_via_bundle(host, dict_cfg, path_repo_root, ltarget, skip_test=False, t0=None):
    """远端直连 GitHub 失败时，自动经 SSH stdin 推送增量 bundle 更新 origin/main 与 main 再同步。"""
    t_start = t0 if t0 is not None else time.monotonic()
    bin_ssh = "ssh.exe" if sys.platform.startswith("win") else "ssh"
    warn(f"[{host}] 远端 git pull 失败，启用 SSH 增量 bundle 离线回退…")

    p_head = subprocess.run(
        [
            bin_ssh, "-o", "BatchMode=yes", "-o", "LogLevel=ERROR",
            str(dict_cfg["ssh"]),
            "cd " + str(dict_cfg["repo"]) + " && git rev-parse HEAD",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if p_head.returncode != 0:
        print_filtered_stderr(p_head.stderr)
        return {"host": host, "ok": False, "exit": p_head.returncode, "head": "unknown", "elapsed": time.monotonic() - t_start}

    remote_head = p_head.stdout.strip().splitlines()[-1].strip()
    bundle_bytes = create_incremental_bundle(path_repo_root, remote_head)

    if bundle_bytes is None:
        print(f"📍 [{host}] 远端 HEAD 已与本机 main 一致（{remote_head[:7]}），跳过拉取直接执行 -local 同步")
        remote_cmd = generate_remote_cmd(dict_cfg, ltarget=ltarget, skip_git=True, skip_test=skip_test, dry_run=False)
        proc = subprocess.run(
            [bin_ssh, "-o", "BatchMode=yes", "-o", "LogLevel=ERROR", str(dict_cfg["ssh"]), remote_cmd],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        stdout_text = proc.stdout or ""
        stderr_text = proc.stderr or ""
    else:
        print(f"📦 [{host}] 推送增量 bundle（{len(bundle_bytes)} B，基线 {remote_head[:7]}）并快进 origin/main…")
        apply_cmd = generate_bundle_apply_cmd(dict_cfg, ltarget=ltarget, skip_test=skip_test)
        proc = subprocess.run(
            [bin_ssh, "-o", "BatchMode=yes", "-o", "LogLevel=ERROR", str(dict_cfg["ssh"]), apply_cmd],
            input=bundle_bytes,
            capture_output=True,
        )
        stdout_text = (proc.stdout or b"").decode("utf-8", errors="replace")
        stderr_text = (proc.stderr or b"").decode("utf-8", errors="replace")

    if stdout_text:
        print(stdout_text.rstrip())
    print_filtered_stderr(stderr_text)
    return {
        "host": host,
        "ok": proc.returncode == 0,
        "exit": proc.returncode,
        "head": parse_sync_head(stdout_text),
        "elapsed": time.monotonic() - t_start,
    }


def run_remote_host(host, dict_cfg, path_repo_root, ltarget, skip_git=False, skip_test=False, dry_run=False):
    print(f"================ ▶️ 远端同步 [{host}] ({dict_cfg['ssh']}:{dict_cfg['repo']})")
    bin_ssh = "ssh.exe" if sys.platform.startswith("win") else "ssh"
    remote_cmd = generate_remote_cmd(
        dict_cfg,
        ltarget=ltarget,
        skip_git=skip_git,
        skip_test=skip_test,
        dry_run=dry_run,
    )
    t0 = time.monotonic()
    proc = subprocess.run(
        [bin_ssh, "-o", "BatchMode=yes", "-o", "LogLevel=ERROR", str(dict_cfg["ssh"]), remote_cmd],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    stderr_text = proc.stderr or ""
    if proc.returncode != 0 and not skip_git and not dry_run and "REMOTE_PULL_FAILED" in stderr_text and "REMOTE_REPO_DIRTY" not in stderr_text:
        print_filtered_stderr(stderr_text)
        return sync_remote_via_bundle(
            host,
            dict_cfg,
            path_repo_root=path_repo_root,
            ltarget=ltarget,
            skip_test=skip_test,
            t0=t0,
        )

    elapsed = time.monotonic() - t0
    if proc.stdout:
        print(proc.stdout.rstrip())
    print_filtered_stderr(stderr_text)

    return {
        "host": host,
        "ok": proc.returncode == 0,
        "exit": proc.returncode,
        "head": parse_sync_head(proc.stdout or ""),
        "elapsed": elapsed,
    }


def build_parser():
    parser = argparse.ArgumentParser(description="统一同步 codex-config（单机 -local 或默认双端 win/macmini 编排）")
    parser.add_argument(
        "-hosts",
        nargs="+",
        default=list(LDEFAULT_HOST),
        help="多端模式下要同步的主机（默认：win macmini；可选追加 zcm6）",
    )
    parser.add_argument(
        "-targets",
        nargs="+",
        default=[],
        help="限定客户端目标（agy codex claude）；省略时按各机已装客户端自动探测",
    )
    parser.add_argument(
        "-repo_root",
        default=str(Path(__file__).resolve().parents[1]),
        help="codex-config 仓库根目录",
    )
    parser.add_argument(
        "-home_dir",
        default=str(Path.home()),
        help="目标用户主目录（默认当前用户 Home，供隔离测试覆盖）",
    )
    parser.add_argument("-local", dest="want_local", action="store_true", help="只同步当前机器，不执行跨机 SSH 与 git pull")
    parser.add_argument("-skip_git", action="store_true", help="跳过 git 干净检查与远端 git pull")
    parser.add_argument("-skip_test", action="store_true", help="跳过安装后的 hook/statusline 自测")
    parser.add_argument("-dry_run", action="store_true", help="仅预览计划动作，不写入文件")
    return parser


### ================ check ================
args = build_parser().parse_args()
path_repo_root = check_repo_layout(Path(args.repo_root).resolve())
path_home = Path(args.home_dir).resolve()
current_host = get_current_host()
lhost = [current_host] if args.want_local else check_hosts(args.hosts)
ltarget_explicit = check_targets(args.targets, path_home) if args.targets else []
### to here

### ================ prepare ================
lremote_host = [host for host in lhost if host != current_host]
if not args.want_local and lremote_host and not args.skip_git:
    check_local_git_ready(path_repo_root)
### to here

### ================ main ================
if args.want_local:
    ltarget_local = check_targets(args.targets, path_home)
    run_local_sync(
        path_repo_root,
        path_home,
        ltarget_local,
        skip_test=args.skip_test,
        dry_run=args.dry_run,
    )
    print("🎉 本机同步完成。")
else:
    lresult = []
    for host in lhost:
        if host == current_host:
            print(f"================ ▶️ 本机同步 [{host}]")
            t0 = time.monotonic()
            ltarget_local = check_targets(args.targets, path_home)
            run_local_sync(
                path_repo_root,
                path_home,
                ltarget_local,
                skip_test=args.skip_test,
                dry_run=args.dry_run,
            )
            lresult.append({
                "host": host,
                "ok": True,
                "exit": 0,
                "head": get_git_head(path_repo_root),
                "elapsed": time.monotonic() - t0,
            })
        else:
            dict_res = run_remote_host(
                host,
                DICT_HOST[host],
                path_repo_root=path_repo_root,
                ltarget=ltarget_explicit,
                skip_git=args.skip_git,
                skip_test=args.skip_test,
                dry_run=args.dry_run,
            )
            lresult.append(dict_res)

    print("================ 📊 多端同步汇总")
    lfailed = []
    for dict_res in lresult:
        mark = "✅" if dict_res["ok"] else "❌"
        print(
            f"  {mark} {dict_res['host']:<8} | HEAD={dict_res['head']:<8} "
            f"| {dict_res['elapsed']:.1f}s | exit={dict_res['exit']}"
        )
        if not dict_res["ok"]:
            lfailed.append(dict_res["host"])

    if lfailed:
        fail(f"以下主机同步失败：{', '.join(lfailed)}")
    print(f"🎉 全部 {len(lresult)} 台主机同步与校验完成。")
### to here

# 手动测试样例（供参考）：
# test_args_local = ["-local", "-dry_run"]
# test_args_all   = ["-hosts", "win", "zcm6", "macmini"]
# test_args_one   = ["-hosts", "zcm6", "-targets", "codex", "claude"]
