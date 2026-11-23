#!/usr/bin/env python3
"""将 codex-config/agy/ 下的适配资产幂等同步到本机 ~/.gemini/（支持 Windows 与 Linux/zcm6）。

不覆盖用户个人 settings.json（保留 trustedWorkspaces / model / 平台差异），
只同步版本化的 agents、hooks（含复用 claude/hooks/gate.json）与 statusline 脚本。

Functions:
    fail            -- 统一错误出口
    check_layout    -- 校验上游仓库资产齐全
    copy_lf         -- 拷贝文本文件并强制统一为 LF（防止跨平台 CRLF 污染）
    build_parser    -- 构造 CLI 参数解析器
"""

import argparse
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

LAGENT_FILE = ["p-reviewer.md", "p-advisor-gaoyang.md"]


def fail(msg):
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def check_layout(path_repo_root):
    """校验结构性前提：agy 资产目录与复用的 gate.json 均存在。"""
    path_agy = path_repo_root / "agy"
    path_gate = path_repo_root / "claude" / "hooks" / "gate.json"
    lrequired = [
        path_agy / "hooks" / "require_skill_agy.py",
        path_agy / "statusline" / "agy_statusline.py",
        path_gate,
    ] + [path_agy / "agents" / name for name in LAGENT_FILE]
    for path_item in lrequired:
        if not path_item.is_file():
            fail(f"缺少上游文件：{path_item}")
    return path_agy, path_gate


def copy_lf(path_src, path_dst, dry_run=False):
    """以 UTF-8 + LF 写入目标文件，保持跨平台（Windows/Linux）一致。"""
    if dry_run:
        print(f"  [dry_run] 同步 {path_src} → {path_dst}")
        return
    path_dst.parent.mkdir(parents=True, exist_ok=True)
    text = path_src.read_text(encoding="utf-8").replace("\r\n", "\n")
    path_dst.write_text(text, encoding="utf-8", newline="\n")
    print(f"✅ 同步 {path_dst}")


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
path_agy, path_gate = check_layout(path_repo_root)
### to here

### ================ prepare ================
lcopy_pair = [
    (path_agy / "hooks" / "require_skill_agy.py", path_gemini / "config" / "hooks" / "require_skill_agy.py"),
    (path_gate, path_gemini / "config" / "hooks" / "gate.json"),
    (path_agy / "statusline" / "agy_statusline.py", path_gemini / "antigravity-cli" / "agy_statusline.py"),
] + [
    (path_agy / "agents" / name, path_gemini / "config" / "agents" / name)
    for name in LAGENT_FILE
]
### to here

### ================ main ================
print("================ 📊 同步 codex-config/agy 资产")
print(f"📁 仓库根 : {path_repo_root}")
print(f"📁 目标   : {path_gemini}")
for path_src, path_dst in lcopy_pair:
    copy_lf(path_src, path_dst, dry_run=args.dry_run)
print(f"🎉 完成，共同步 {len(lcopy_pair)} 个文件。")
### to here
