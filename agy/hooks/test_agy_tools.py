#!/usr/bin/env python3
"""require_skill_agy.py 与 agy_statusline.py 的自测脚本。"""

import json
import sys
import tempfile
from pathlib import Path

PATH_AGY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PATH_AGY_ROOT / "hooks"))
sys.path.insert(0, str(PATH_AGY_ROOT / "statusline"))

import require_skill_agy as rsg
import agy_statusline as asl

PATH_GATE = Path(__file__).resolve().parents[2] / "claude" / "hooks" / "gate.json"


def check_skill_gate():
    with tempfile.TemporaryDirectory() as tmp:
        path_tmp = Path(tmp)
        path_tx = path_tmp / "transcript.jsonl"
        path_tx.write_text('{"info": "skills list has p-code-style"}\n', encoding="utf-8")

        # 1. 未读 SKILL.md 写 .py -> 首次必须 deny
        dict_p1 = {
            "conversationId": "conv-test-1",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {"name": "write_file", "args": {"Path": "demo.py"}},
        }
        dict_r1 = rsg.check_tool_call(dict_p1, path_gate=PATH_GATE, path_marker_dir=path_tmp)
        assert dict_r1.get("decision") == "deny", f"Expected deny, got {dict_r1}"
        assert "p-code-style" in dict_r1.get("reason", ""), dict_r1

        # 2. 同一会话第二次写 .py -> two-try 放行
        dict_r2 = rsg.check_tool_call(dict_p1, path_gate=PATH_GATE, path_marker_dir=path_tmp)
        assert dict_r2 == {}, f"Expected allow ({{}}) on retry, got {dict_r2}"

        # 3. 写入 transcript 表示已用 read_file 读过 SKILL.md -> 新会话直接放行
        path_tx.write_text(
            '{"tool": "read_file", "args": {"Path": "C:\\\\Users\\\\louis\\\\.gemini\\\\config\\\\skills\\\\p-code-style\\\\SKILL.md"}}\n',
            encoding="utf-8",
        )
        dict_p3 = dict(dict_p1, conversationId="conv-test-2")
        dict_r3 = rsg.check_tool_call(dict_p3, path_gate=PATH_GATE, path_marker_dir=path_tmp)
        assert dict_r3 == {}, f"Expected allow after reading SKILL.md, got {dict_r3}"

        # 4. git commit 命令门 -> 首次 deny p-git-commit
        dict_p4 = {
            "conversationId": "conv-test-3",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {"name": "run_command", "args": {"CommandLine": "git commit -m 'test'"}},
        }
        dict_r4 = rsg.check_tool_call(dict_p4, path_gate=PATH_GATE, path_marker_dir=path_tmp)
        assert dict_r4.get("decision") == "deny" and "p-git-commit" in dict_r4.get("reason", ""), dict_r4

        # 5. call_mcp_tool windows-mcp -> 首次 deny p-windows-desktop
        dict_p5 = {
            "conversationId": "conv-test-4",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {
                "name": "call_mcp_tool",
                "args": {"ServerName": "windows-mcp", "ToolName": "Click"},
            },
        }
        dict_r5 = rsg.check_tool_call(dict_p5, path_gate=PATH_GATE, path_marker_dir=path_tmp)
        assert dict_r5.get("decision") == "deny" and "p-windows-desktop" in dict_r5.get("reason", ""), dict_r5

    print("✅ require_skill_agy 全部 5 项断言通过")


def check_skill_gate_cli_stdout():
    """验证 CLI 进程入口契约：放行必须空 stdout + exit 0（输出 '{}' 会被 agy 误判为 deny）。"""
    import subprocess
    path_script = PATH_AGY_ROOT / "hooks" / "require_skill_agy.py"
    proc = subprocess.run(
        [sys.executable, str(path_script)],
        input="{}",
        text=True,
        capture_output=True,
        check=True,
    )
    assert proc.stdout == "", f"Expected empty stdout on allow, got {proc.stdout!r}"
    print("✅ require_skill_agy CLI 空 stdout 放行契约断言通过")


def check_statusline():
    dict_low = {
        "context_window": {
            "total_input_tokens": 120000,
            "context_window_size": 1048576,
            "used_percentage": 11.4,
            "current_usage": {"input_tokens": 90000, "cache_read_input_tokens": 30000, "cache_creation_input_tokens": 0},
        },
        "cost": {"total_usd": 0.123},
    }
    out_low = asl.generate_status(dict_low)
    assert "120k/1049k" in out_low and "350k" not in out_low and "$0.123" in out_low, out_low

    dict_high = {
        "context_window": {
            "total_input_tokens": 360000,
            "context_window_size": 1048576,
            "used_percentage": 34.3,
            "current_usage": {"input_tokens": 200000, "cache_read_input_tokens": 160000, "cache_creation_input_tokens": 0},
        }
    }
    out_high = asl.generate_status(dict_high)
    assert ">350k" in out_high and "\033[1;31m" in out_high, out_high
    print(f"✅ agy_statusline 全部断言通过\n   正常态: {out_low}\n   预警态: {out_high}")


if __name__ == "__main__":
    check_skill_gate()
    check_skill_gate_cli_stdout()
    check_statusline()
