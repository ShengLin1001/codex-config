#!/usr/bin/env python3
"""require_skill_agy.py 与 agy_statusline.py 的跨平台自测脚本（不依赖宿主机真实 skills 目录）。"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

PATH_AGY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PATH_AGY_ROOT / "hooks"))
sys.path.insert(0, str(PATH_AGY_ROOT / "statusline"))

import require_skill_agy as rsg
import agy_statusline as asl

PATH_GATE = Path(__file__).resolve().parents[2] / "claude" / "hooks" / "gate.json"


def generate_fake_skills(path_root, lskill):
    """在临时目录生成隔离的虚拟 skills，确保 Windows 与 zcm6 双端测试结果一致。"""
    for skill in lskill:
        path_dir = path_root / skill
        path_dir.mkdir(parents=True, exist_ok=True)
        (path_dir / "SKILL.md").write_text(f"---\nname: {skill}\n---\n", encoding="utf-8")
    return [path_root]


def check_skill_gate():
    with tempfile.TemporaryDirectory() as tmp:
        path_tmp = Path(tmp)
        lskill_root = generate_fake_skills(
            path_tmp / "skills",
            ["p-code-style", "p-git-commit", "p-windows-desktop"],
        )
        path_tx = path_tmp / "transcript.jsonl"

        # 构造含假阳性诱饵的 transcript：
        # 1) GENERIC 节点字面出现 SKILL.md 路径；2) write_file 编辑 SKILL.md 本身
        # 两者都绝不能被误判为“已读取加载该 skill”。
        lfake_lines = [
            json.dumps({"type": "GENERIC", "content": 'demo "Path": "C:\\\\Users\\\\a\\\\skills\\\\p-code-style\\\\SKILL.md"'}),
            json.dumps({
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {"name": "write_file", "args": {"Path": '"C:\\\\Users\\\\a\\\\skills\\\\p-code-style\\\\SKILL.md"'}},
                ],
            }),
        ]
        path_tx.write_text("\n".join(lfake_lines) + "\n", encoding="utf-8")

        # 1. 未用 read_file 读 SKILL.md 写 .py -> 必须 deny（不被假阳性绕过）
        dict_p1 = {
            "conversationId": "conv-1",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {"name": "write_file", "args": {"Path": "demo.py"}},
        }
        dict_r1 = rsg.check_tool_call(dict_p1, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert dict_r1.get("decision") == "deny" and "p-code-style" in dict_r1.get("reason", ""), dict_r1

        # 2. 同会话第二次写 .py -> two-try 放行
        dict_r2 = rsg.check_tool_call(dict_p1, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert dict_r2 == {}, dict_r2

        # 3. 真实 agy transcript.jsonl 格式（二次引号转义的 Windows Path）-> 必须识别为已加载并放行
        real_read_line = json.dumps({
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {
                    "name": "read_file",
                    "args": {
                        "Path": '"C:\\\\Users\\\\louis\\\\.gemini\\\\config\\\\skills\\\\p-code-style\\\\SKILL.md"'
                    },
                }
            ],
        })
        path_tx.write_text(real_read_line + "\n", encoding="utf-8")
        dict_p3 = dict(dict_p1, conversationId="conv-2")
        dict_r3 = rsg.check_tool_call(dict_p3, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert dict_r3 == {}, f"Real double-quoted transcript format must be recognized: {dict_r3}"

        # 4. git commit 命令门 -> 首次 deny p-git-commit
        dict_p4 = {
            "conversationId": "conv-3",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {"name": "run_command", "args": {"CommandLine": "git commit -m 'test'"}},
        }
        dict_r4 = rsg.check_tool_call(dict_p4, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert dict_r4.get("decision") == "deny" and "p-git-commit" in dict_r4.get("reason", ""), dict_r4

        # 5. windows-mcp 接管动作 Click -> deny；只读/命令行动作 PowerShell & ControlStatus -> 放行不误拦
        dict_p5_click = {
            "conversationId": "conv-4",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {"name": "call_mcp_tool", "args": {"ServerName": "windows-mcp", "ToolName": "Click"}},
        }
        dict_r5 = rsg.check_tool_call(dict_p5_click, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert dict_r5.get("decision") == "deny" and "p-windows-desktop" in dict_r5.get("reason", ""), dict_r5

        dict_p5_ps = {
            "conversationId": "conv-5",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {"name": "call_mcp_tool", "args": {"ServerName": "windows-mcp", "ToolName": "PowerShell"}},
        }
        dict_r5_ps = rsg.check_tool_call(dict_p5_ps, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert dict_r5_ps == {}, f"windows-mcp PowerShell should not be blocked: {dict_r5_ps}"

        # 6. 非法 args 类型 fail-open
        dict_bad = {"conversationId": "conv-6", "toolCall": {"name": "write_file", "args": "not-a-dict"}}
        assert rsg.check_tool_call(dict_bad, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root) == {}

    print("✅ require_skill_agy 全部 6 项逻辑与真实 transcript 断言通过")


def check_cli_contracts():
    """验证 CLI 进程入口的二进制 stdout（纯 LF 无 CR、放行空 stdout、UTF-8 中文 stdin）。"""
    path_hook = PATH_AGY_ROOT / "hooks" / "require_skill_agy.py"
    p_hook = subprocess.run(
        [sys.executable, str(path_hook)],
        input='{"lastUserInput": "中文测试啦"}'.encode("utf-8"),
        capture_output=True,
        check=True,
    )
    assert p_hook.stdout == b"", f"Expected empty stdout on allow, got {p_hook.stdout!r}"

    path_sl = PATH_AGY_ROOT / "statusline" / "agy_statusline.py"
    payload = json.dumps({
        "conversation_title": "中文迁移中",
        "context_window": {
            "total_input_tokens": 200000,
            "context_window_size": 1048576,
            "used_percentage": 19.0,
            "current_usage": {"input_tokens": 90000, "cache_read_input_tokens": 30000, "cache_creation_input_tokens": 0},
        },
        "cost": {"total_usd": 0.123},
    }, ensure_ascii=False).encode("utf-8")
    p_sl = subprocess.run([sys.executable, str(path_sl)], input=payload, capture_output=True, check=True)
    assert b"\r" not in p_sl.stdout, f"StatusLine output must be LF-only (no CR): {p_sl.stdout!r}"
    text_low = p_sl.stdout.decode("utf-8").strip()
    assert "120k/1.0M (11.4%)" in text_low and "$0.123" in text_low, text_low

    # 预警态 (>= 350k)
    dict_high = {
        "context_window": {
            "total_input_tokens": 400000,
            "context_window_size": 1048576,
            "current_usage": {"input_tokens": 200000, "cache_read_input_tokens": 160000, "cache_creation_input_tokens": 0},
        }
    }
    out_high = asl.generate_status(dict_high)
    assert ">350k" in out_high and "\033[1;31m" in out_high and "360k/1.0M (34.3%)" in out_high, out_high

    # 缺失 current_usage 回退累计值 -> 带 Σ 标记，不误报 >350k
    dict_cum = {"context_window": {"total_input_tokens": 500000, "context_window_size": 1048576}}
    out_cum = asl.generate_status(dict_cum)
    assert "Σ500k/1.0M" in out_cum and ">350k" not in out_cum, out_cum

    print(f"✅ CLI 契约与 statusLine 全部断言通过\n   正常态: {text_low}\n   预警态: {out_high}\n   累计态: {out_cum}")


if __name__ == "__main__":
    check_skill_gate()
    check_cli_contracts()
