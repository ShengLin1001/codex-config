#!/usr/bin/env python3
"""pei_ai_univ_sync.py 的隔离自测（在临时 Home 目录验证 agy/codex/claude 同步、链接幂等与远端命令生成）。"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

PATH_REPO = Path(__file__).resolve().parents[1]
PATH_SYNC = PATH_REPO / "scripts" / "pei_ai_univ_sync.py"


def run_sync(largs):
    return subprocess.run(
        [sys.executable, str(PATH_SYNC)] + largs,
        cwd=str(PATH_REPO),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def check_local_isolated_sync():
    """在临时 Home 中跑完整 -local 同步，验证 agy/codex/claude 落盘、链接复用与不破坏第三方 skill。"""
    with tempfile.TemporaryDirectory(prefix="sync-test-") as tmp:
        path_home = Path(tmp).resolve()
        # 模拟已有第三方 skill（如 deja-search），验证同步不删除也不破坏
        path_third = path_home / ".agents" / "skills" / "third-party-keep"
        path_third.mkdir(parents=True)
        (path_third / "SKILL.md").write_text("---\nname: third-party-keep\n---\n", encoding="utf-8")

        # 模拟已有个人 settings.json，验证 install_hook 幂等合并且保留个人字段
        path_claude_cfg = path_home / ".claude" / "settings.json"
        path_claude_cfg.parent.mkdir(parents=True)
        path_claude_cfg.write_text(json.dumps({"customFlag": "keep-me"}) + "\n", encoding="utf-8")
        (path_home / ".gemini").mkdir(parents=True)

        # 1. dry_run 不得写任何文件
        p_dry = run_sync(["-local", "-home_dir", str(path_home), "-targets", "agy", "codex", "claude", "-dry_run"])
        assert p_dry.returncode == 0, p_dry.stdout + p_dry.stderr
        assert not (path_home / ".agents" / "skills" / "p-response-letter").exists()
        assert not (path_home / ".claude" / "agents").exists()

        # 2. 首次正式同步（含 agy + codex + claude 及 hook 自测）
        p_run1 = run_sync(["-local", "-home_dir", str(path_home), "-targets", "agy", "codex", "claude"])
        assert p_run1.returncode == 0, p_run1.stdout + p_run1.stderr

        # 验证 agy 副本、显式开关注入、codex 镜像、claude 链接、claude hooks & agents
        assert (path_home / ".gemini" / "config" / "hooks" / "require_skill_agy.py").is_file()
        assert (path_home / ".gemini" / "config" / "agents" / "p-reviewer.md").is_file()
        assert (path_home / ".gemini" / "config" / "agents" / "p-advisor-gaoyang.md").is_file()
        assert (path_home / ".gemini" / "config" / "agents" / "p-prose-editor.md").is_file()
        assert (path_home / ".gemini" / "config" / "skills" / "p-response-letter" / "SKILL.md").is_file()
        assert (path_home / ".agents" / "skills" / "p-response-letter" / "SKILL.md").is_file()
        assert (path_home / ".agents" / "skills" / "third-party-keep" / "SKILL.md").is_file()

        path_cl_resp = path_home / ".claude" / "skills" / "p-response-letter"
        assert path_cl_resp.exists()
        assert path_cl_resp.resolve() == (path_home / ".agents" / "skills" / "p-response-letter").resolve()
        assert (path_home / ".claude" / "agents" / "p-reviewer.md").is_file()
        assert (path_home / ".claude" / "agents" / "p-advisor-gaoyang.md").is_file()
        assert (path_home / ".claude" / "agents" / "p-prose-editor.md").is_file()

        dict_cfg = json.loads(path_claude_cfg.read_text(encoding="utf-8"))
        assert dict_cfg.get("customFlag") == "keep-me", dict_cfg
        assert "PreToolUse" in dict_cfg.get("hooks", {}), dict_cfg

        # 3. 第二次幂等重跑：应复用全部链接（新建链接 0），并检测 ~/.codex/skills 同名副本 + 孤儿 rule/skill 只读告警（不自动删）
        path_legacy_dup = path_home / ".codex" / "skills" / "p-response-letter"
        path_legacy_dup.mkdir(parents=True)
        (path_legacy_dup / "SKILL.md").write_text("# legacy\n", encoding="utf-8")
        path_orphan_rule = path_home / ".gemini" / "config" / "rules" / "ponytail.md"
        path_orphan_rule.write_text("# orphan rule\n", encoding="utf-8")
        path_orphan_agents = path_home / ".agents" / "skills" / "p-obsolete-skill"
        path_orphan_agents.mkdir(parents=True)
        path_orphan_claude = path_home / ".claude" / "skills" / "p-obsolete-skill"
        path_orphan_claude.mkdir(parents=True)

        p_run2 = run_sync(["-local", "-home_dir", str(path_home), "-targets", "agy", "codex", "claude", "-skip_test"])
        assert p_run2.returncode == 0, p_run2.stdout + p_run2.stderr
        assert "新建链接 0" in p_run2.stdout, p_run2.stdout
        assert "同名历史副本" in p_run2.stdout and "p-response-letter" in p_run2.stdout, p_run2.stdout
        assert "孤儿 rule 残留" in p_run2.stdout and "ponytail.md" in p_run2.stdout, p_run2.stdout
        assert "孤儿 p-* skill" in p_run2.stdout and "p-obsolete-skill" in p_run2.stdout, p_run2.stdout
        assert path_orphan_rule.is_file() and path_orphan_agents.is_dir() and path_orphan_claude.is_dir()

    print("✅ pei_ai_univ_sync 本地隔离同步、链接幂等与设置保留断言通过")


def check_macmini_autodetect_skips_claude():
    """模拟 macmini（有 ~/.gemini、~/.agents 与仅含 CLAUDE.md 的 ~/.claude），确认不误装 claude hooks/agents。"""
    with tempfile.TemporaryDirectory(prefix="sync-mac-test-") as tmp:
        path_home = Path(tmp).resolve()
        (path_home / ".gemini").mkdir()
        (path_home / ".agents").mkdir()
        (path_home / ".claude").mkdir()
        (path_home / ".claude" / "CLAUDE.md").write_text("# mock\n", encoding="utf-8")

        # 仅在未安装 claude CLI 的环境或验证逻辑本身：直接抽取 check_targets 并模拟 which 返回 None
        src = PATH_SYNC.read_text(encoding="utf-8")
        start = src.index("def check_targets(")
        end = src.index("\n\ndef check_repo_layout(", start)

        class _FakeShutil:
            @staticmethod
            def which(_name):
                return None

        ns = {"LALL_TARGET": ["agy", "codex", "claude"], "shutil": _FakeShutil, "fail": lambda m: (_ for _ in ()).throw(RuntimeError(m))}
        exec(src[start:end], ns)
        ldetected = ns["check_targets"]([], path_home)
        assert ldetected == ["agy", "codex"], ldetected

        # 有 ~/.claude/hooks 时才自动包含 claude
        (path_home / ".claude" / "hooks").mkdir()
        ldetected2 = ns["check_targets"]([], path_home)
        assert ldetected2 == ["agy", "codex", "claude"], ldetected2

    print("✅ check_targets 自动探测（区分 macmini 与完整 Claude 环境）断言通过")


def check_remote_cmd_builder():
    """验证远端命令构造与离线 bundle 应用命令：含 UTF-8、zcm6 代理、脏库中断与参数透传。"""
    src = PATH_SYNC.read_text(encoding="utf-8")
    start = src.index("def generate_remote_cmd(")
    end = src.index("\n\ndef generate_bundle_apply_cmd(", start)
    ns = {}
    exec(src[start:end], ns)
    fn = ns["generate_remote_cmd"]

    cmd_zcm6 = fn(
        {"repo": "~/mysoft/pei/codex-config", "proxy_env": "export HTTPS_PROXY=http://127.0.0.1:37897", "python": "~/mysoft/env/pyenv/codex/bin/python"},
        ltarget=[],
        skip_git=False,
        skip_test=False,
        dry_run=False,
    )
    assert "PYTHONUTF8=1" in cmd_zcm6
    assert "HTTPS_PROXY=http://127.0.0.1:37897" in cmd_zcm6
    assert "REMOTE_REPO_DIRTY" in cmd_zcm6
    assert "REMOTE_PULL_FAILED" in cmd_zcm6
    assert "git pull --ff-only origin main" in cmd_zcm6
    assert "~/mysoft/env/pyenv/codex/bin/python scripts/pei_ai_univ_sync.py -local" in cmd_zcm6

    cmd_mac_dry = fn(
        {"repo": "~/workspaces/core/codex-config", "proxy_env": "", "python": "python3"},
        ltarget=["agy", "codex"],
        skip_git=False,
        skip_test=True,
        dry_run=True,
    )
    assert "git fetch origin" in cmd_mac_dry and "git pull" not in cmd_mac_dry
    assert "-targets agy codex -skip_test -dry_run" in cmd_mac_dry

    start_b = src.index("def generate_bundle_apply_cmd(")
    end_b = src.index("\n\ndef create_incremental_bundle(", start_b)
    exec(src[start_b:end_b], ns)
    cmd_bundle = ns["generate_bundle_apply_cmd"](
        {"repo": "~/mysoft/pei/codex-config", "python": "~/mysoft/env/pyenv/codex/bin/python"},
        ltarget=["agy"],
        skip_test=False,
    )
    assert "mktemp /tmp/codex-sync.XXXXXX)" in cmd_bundle
    assert "refs/heads/main:refs/remotes/origin/main" in cmd_bundle
    assert "git merge --ff-only origin/main" in cmd_bundle
    assert "-targets agy </dev/null" in cmd_bundle
    print("✅ generate_remote_cmd 与 generate_bundle_apply_cmd 断言通过")


def check_incremental_bundle_roundtrip():
    """用两个临时 git 仓库实测 create_incremental_bundle + 快进更新 refs/remotes/origin/main 与 main。"""
    src = PATH_SYNC.read_text(encoding="utf-8")
    start = src.index("def create_incremental_bundle(")
    end = src.index("\n\ndef print_filtered_stderr(", start)
    ns = {
        "Path": Path,
        "subprocess": subprocess,
        "tempfile": tempfile,
        "fail": lambda m: (_ for _ in ()).throw(RuntimeError(m)),
    }
    exec(src[start:end], ns)
    fn_bundle = ns["create_incremental_bundle"]

    with tempfile.TemporaryDirectory(prefix="sync-bundle-test-") as tmp:
        path_tmp = Path(tmp).resolve()
        path_local = path_tmp / "local"
        path_remote = path_tmp / "remote"
        path_local.mkdir()

        def git(path_cwd, *largs):
            return subprocess.run(
                ["git", "-C", str(path_cwd), *largs],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()

        git(path_local, "init", "-b", "main")
        git(path_local, "config", "user.name", "Test")
        git(path_local, "config", "user.email", "test@example.com")
        (path_local / "a.txt").write_text("v1\n", encoding="utf-8")
        git(path_local, "add", "a.txt")
        git(path_local, "commit", "-m", "init")
        base_head = git(path_local, "rev-parse", "HEAD")

        # 克隆模拟远端仓库（初始停在 base_head）
        subprocess.run(["git", "clone", str(path_local), str(path_remote)], check=True, capture_output=True)

        # 相同提交返回 None（避免生成空 bundle）
        assert fn_bundle(path_local, base_head) is None

        # 本机新增提交后生成增量 bundle
        (path_local / "a.txt").write_text("v2\n", encoding="utf-8")
        git(path_local, "add", "a.txt")
        git(path_local, "commit", "-m", "v2")
        new_head = git(path_local, "rev-parse", "HEAD")

        bundle_bytes = fn_bundle(path_local, base_head)
        assert bundle_bytes and bundle_bytes.startswith(b"# v2 git bundle"), bundle_bytes[:30]

        path_bfile = path_tmp / "recv_bundle"
        path_bfile.write_bytes(bundle_bytes)
        git(path_remote, "fetch", str(path_bfile), "refs/heads/main:refs/remotes/origin/main")
        git(path_remote, "merge", "--ff-only", "origin/main")

        assert git(path_remote, "rev-parse", "HEAD") == new_head
        assert git(path_remote, "rev-parse", "origin/main") == new_head
        assert git(path_remote, "status", "-sb") == "## main...origin/main"

    print("✅ create_incremental_bundle 端到端增量打包与 origin/main 快进断言通过")


if __name__ == "__main__":
    check_local_isolated_sync()
    check_macmini_autodetect_skips_claude()
    check_remote_cmd_builder()
    check_incremental_bundle_roundtrip()
    print("🎉 pei_ai_univ_sync 全部自测通过")
