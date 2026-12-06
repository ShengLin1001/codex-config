#!/usr/bin/env python3
"""require_skill_agy.py 与 agy_statusline.py 的跨平台自测脚本（不依赖宿主机真实 skills 目录）。"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

PATH_AGY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PATH_AGY_ROOT))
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
            ["p-code-style", "p-git-commit", "p-windows-desktop", "p-hpc-workflow"],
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

        # 5. windows-mcp 任何工具（Click 与只读的 PowerShell）首次都 deny，与 Claude 侧一致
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
        assert dict_r5_ps.get("decision") == "deny" and "p-windows-desktop" in dict_r5_ps.get("reason", ""), dict_r5_ps

        # 6. 非法 args 类型 fail-open
        dict_bad = {"conversationId": "conv-6", "toolCall": {"name": "write_file", "args": "not-a-dict"}}
        assert rsg.check_tool_call(dict_bad, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root) == {}

        # 7. 跨集群超算提交与输入文件 -> deny p-hpc-workflow；只读 squeue 放行；加载后放行
        dict_p7_cmd = {
            "conversationId": "conv-7",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {"name": "run_command", "args": {"CommandLine": 'ssh zcm6 "cd ~/work && pei_slurm_univ_sbatch_retry sub.vasp"'}},
        }
        dict_r7 = rsg.check_tool_call(dict_p7_cmd, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert dict_r7.get("decision") == "deny" and "p-hpc-workflow" in dict_r7.get("reason", ""), dict_r7

        dict_p7_incar = {
            "conversationId": "conv-8",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {"name": "write_file", "args": {"Path": "F:/work/case1/INCAR"}},
        }
        dict_r7_incar = rsg.check_tool_call(dict_p7_incar, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert dict_r7_incar.get("decision") == "deny" and "p-hpc-workflow" in dict_r7_incar.get("reason", ""), dict_r7_incar

        dict_p7_sq = {
            "conversationId": "conv-9",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {"name": "run_command", "args": {"CommandLine": 'ssh zcm6 "squeue -u $USER"'}},
        }
        assert rsg.check_tool_call(dict_p7_sq, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root) == {}

        hpc_read_line = json.dumps({
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "read_file", "args": {"Path": '"C:\\\\Users\\\\louis\\\\.gemini\\\\config\\\\skills\\\\p-hpc-workflow\\\\SKILL.md"'}}
            ],
        })
        path_tx.write_text(hpc_read_line + "\n", encoding="utf-8")
        dict_p7_ok = dict(dict_p7_cmd, conversationId="conv-10")
        assert rsg.check_tool_call(dict_p7_ok, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root) == {}

    print("✅ require_skill_agy 全部 7 项逻辑与真实 transcript 断言通过")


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


def check_skill_md_injection():
    """验证 install_agy 的 disable-model-invocation 注入（保持换行符、幂等、不破坏无 frontmatter 文本）。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("install_agy_mod", PATH_AGY_ROOT / "install_agy.py")
    # install_agy.py 顶层会执行 argparse，因此只抽取纯函数逻辑或通过子进程 dry_run 验证；
    # 直接测试 generate_agy_skill_md 的源码函数体前先用正则/解析不触发顶层。
    src = (PATH_AGY_ROOT / "install_agy.py").read_text(encoding="utf-8")
    ns = {"KEY_DISABLE": "disable-model-invocation"}
    start = src.index("def generate_agy_skill_md(")
    end = src.index("\n\ndef copy_skill(", start)
    exec(src[start:end], ns)
    fn = ns["generate_agy_skill_md"]

    sample_lf = "---\nname: p-tdd\ndescription: test\n---\n\nbody\n"
    out_lf = fn(sample_lf)
    assert "disable-model-invocation: true\n---" in out_lf and fn(out_lf) == out_lf, out_lf

    sample_crlf = "---\r\nname: p-tdd\r\n---\r\nbody\r\n"
    out_crlf = fn(sample_crlf)
    assert "disable-model-invocation: true\r\n---" in out_crlf and fn(out_crlf) == out_crlf, out_crlf

    assert fn("no frontmatter\n") == "no frontmatter\n"
    print("✅ install_agy 显式 skill 开关注入断言通过")


if __name__ == "__main__":
    check_skill_gate()
    check_cli_contracts()
    check_skill_md_injection()
