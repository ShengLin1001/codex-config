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
import restore_compacted_context_agy as rcc
import guard_empty_stop_agy as ges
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
            [
                "p-code-style", "p-plot-figure", "p-agent-doc-writing", "p-git-commit",
                "p-windows-desktop", "p-android-phone", "p-edge-browser", "p-hpc-workflow", "officecli",
                "p-daily-memory-hygiene", "p-md2word", "p-response-letter", "p-article-polishing",
            ],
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
            "toolCall": {"name": "write_file", "args": {"Path": "demo.py", "Content": "x = 1\n"}},
        }
        dict_r1 = rsg.check_tool_call(dict_p1, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert dict_r1.get("decision") == "deny" and "p-code-style" in dict_r1.get("reason", ""), dict_r1

        # 2. 同会话第二次写 .py -> two-try 放行
        dict_r2 = rsg.check_tool_call(dict_p1, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert dict_r2 == {}, dict_r2

        # 3. 真实 agy transcript.jsonl 格式（二次引号转义的 Windows Path）-> 识别已加载并放行；
        #    写入 CHECKPOINT（压缩边界）后，同会话必须重置并再次 deny！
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

        checkpoint_line = json.dumps({"type": "CHECKPOINT", "content": "# Resuming from a compaction"})
        path_tx.write_text(real_read_line + "\n" + checkpoint_line + "\n", encoding="utf-8")
        dict_r3_post = rsg.check_tool_call(dict_p3, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert dict_r3_post.get("decision") == "deny" and "p-code-style" in dict_r3_post.get("reason", ""), dict_r3_post
        # 新轮次 c1 的第二次尝试仍走 two-try 放行
        assert rsg.check_tool_call(dict_p3, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root) == {}

        # 4. git commit 与 git -C <dir> commit 命令门 -> 首次 deny p-git-commit
        for idx, git_cmd in enumerate(["git commit -m 'test'", "git -C F:/core/codex-config commit -m 'test'"]):
            dict_p4 = {
                "conversationId": f"conv-git-{idx}",
                "transcriptPath": str(path_tx),
                "cwd": str(path_tmp),
                "toolCall": {"name": "run_command", "args": {"CommandLine": git_cmd}},
            }
            dict_r4 = rsg.check_tool_call(dict_p4, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
            assert dict_r4.get("decision") == "deny" and "p-git-commit" in dict_r4.get("reason", ""), (git_cmd, dict_r4)

        # 5. windows-mcp / playwright / adb 门禁验证
        for conv, tc, expect in [
            ("conv-w1", {"name": "call_mcp_tool", "args": {"ServerName": "windows-mcp", "ToolName": "Click"}}, "p-windows-desktop"),
            ("conv-w2", {"name": "call_mcp_tool", "args": {"ServerName": "windows-mcp", "ToolName": "PowerShell"}}, "p-windows-desktop"),
            ("conv-pw", {"name": "call_mcp_tool", "args": {"ServerName": "playwright", "ToolName": "browser_click"}}, "p-edge-browser"),
            ("conv-adb", {"name": "run_command", "args": {"CommandLine": "adb devices"}}, "p-android-phone"),
        ]:
            dict_r = rsg.check_tool_call(
                {"conversationId": conv, "transcriptPath": str(path_tx), "cwd": str(path_tmp), "toolCall": tc},
                path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
            )
            assert dict_r.get("decision") == "deny" and expect in dict_r.get("reason", ""), (conv, dict_r)

        # 6. 非法 args 类型 fail-open
        dict_bad = {"conversationId": "conv-6", "toolCall": {"name": "write_file", "args": "not-a-dict"}}
        assert rsg.check_tool_call(dict_bad, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root) == {}

        # 7. content_gates：annni_kappa.py(matplotlib) / edit 磁盘已有绘图文件 / config.py 不误报 / draw_fig11.py(pptx)
        dict_plot_new = {
            "conversationId": "conv-7a",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {"name": "write_file", "args": {"Path": "annni_kappa.py", "Content": "import matplotlib.pyplot as plt\n"}},
        }
        r_plot_new = rsg.check_tool_call(dict_plot_new, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert r_plot_new.get("decision") == "deny" and "p-plot-figure" in r_plot_new.get("reason", ""), r_plot_new

        path_disk_plot = path_tmp / "gsfe.py"
        path_disk_plot.write_text("from mymetal.universal.plot.plot import my_plot\nval = 1\n", encoding="utf-8")
        dict_plot_edit = {
            "conversationId": "conv-7b",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {"name": "edit_file", "args": {"Path": str(path_disk_plot), "Target": "val = 1", "Replacement": "val = 2"}},
        }
        r_plot_edit = rsg.check_tool_call(dict_plot_edit, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert r_plot_edit.get("decision") == "deny" and "p-plot-figure" in r_plot_edit.get("reason", ""), r_plot_edit

        dict_cfg = {
            "conversationId": "conv-7c",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {"name": "write_file", "args": {"Path": "config.py", "Content": "DEBUG = True\n"}},
        }
        r_cfg = rsg.check_tool_call(dict_cfg, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert r_cfg.get("decision") == "deny" and "p-code-style" in r_cfg.get("reason", "") and "p-plot-figure" not in r_cfg.get("reason", ""), r_cfg

        dict_pptx_py = {
            "conversationId": "conv-7d",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp),
            "toolCall": {"name": "write_file", "args": {"Path": "draw_fig11.py", "Content": "from pptx import Presentation\n"}},
        }
        r_pptx = rsg.check_tool_call(dict_pptx_py, path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root)
        assert r_pptx.get("decision") == "deny" and "officecli" in r_pptx.get("reason", "") and "p-plot-figure" not in r_pptx.get("reason", "") and "p-md2word" not in r_pptx.get("reason", ""), r_pptx

        # 8. p-hpc-workflow：裸 ssh/scp/rsync、#SBATCH 脚本、Python 提交驱动脚本均命中；cat ~/.ssh/config 不误拦
        for idx, cmd in enumerate(['ssh zcm6 "ls"', 'SSH new-hpc "sinfo"', 'scp a nc-n40:~/run/', 'rsync -az a/ b:c/']):
            r_hpc = rsg.check_tool_call(
                {"conversationId": f"conv-8-{idx}", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
                 "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
                path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
            )
            assert r_hpc.get("decision") == "deny" and "p-hpc-workflow" in r_hpc.get("reason", ""), (cmd, r_hpc)

        r_safe_ssh = rsg.check_tool_call(
            {"conversationId": "conv-8-safe", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
             "toolCall": {"name": "run_command", "args": {"CommandLine": "cat ~/.ssh/config"}}},
            path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
        )
        assert r_safe_ssh == {}, r_safe_ssh

        r_run_sh = rsg.check_tool_call(
            {"conversationId": "conv-8-sh", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
             "toolCall": {"name": "write_file", "args": {"Path": "run.sh", "Content": "#!/bin/bash\n#SBATCH -p gpu_4090\n"}}},
            path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
        )
        assert r_run_sh.get("decision") == "deny" and "p-hpc-workflow" in r_run_sh.get("reason", ""), r_run_sh

        r_rules_doc = rsg.check_tool_call(
            {"conversationId": "conv-8-doc", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
             "toolCall": {"name": "write_file", "args": {"Path": ".agents/rules/foo.md", "Content": "# rule\n"}}},
            path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
        )
        assert r_rules_doc.get("decision") == "deny" and "p-agent-doc-writing" in r_rules_doc.get("reason", ""), r_rules_doc

        hpc_read_line = json.dumps({
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "read_file", "args": {"Path": '"C:\\\\Users\\\\louis\\\\.gemini\\\\config\\\\skills\\\\p-hpc-workflow\\\\SKILL.md"'}}
            ],
        })
        path_tx.write_text(hpc_read_line + "\n", encoding="utf-8")
        r_hpc_ok = rsg.check_tool_call(
            {"conversationId": "conv-8-ok", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
             "toolCall": {"name": "run_command", "args": {"CommandLine": 'ssh zcm6 "sbatch sub.vasp"'}}},
            path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
        )
        assert r_hpc_ok == {}, r_hpc_ok

        # 9. p-daily-memory-hygiene：仅拦 sidecar.json 与 scan_recent_sessions.py 写入，放行 latest-hygiene.md 与定时扫描（防 08:00 自锁）
        r_hyg_json = rsg.check_tool_call(
            {"conversationId": "conv-9a", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
             "toolCall": {"name": "edit_file", "args": {"Path": r"C:\Users\louis\.gemini\config\sidecars\daily-memory-hygiene\sidecar.json"}}},
            path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
        )
        assert r_hyg_json.get("decision") == "deny" and "p-daily-memory-hygiene" in r_hyg_json.get("reason", ""), r_hyg_json

        r_hyg_py = rsg.check_tool_call(
            {"conversationId": "conv-9b", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
             "toolCall": {"name": "write_file", "args": {"Path": r"C:\Users\louis\.gemini\config\sidecars\daily-memory-hygiene\scan_recent_sessions.py", "Content": "x = 1\n"}}},
            path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
        )
        assert r_hyg_py.get("decision") == "deny" and "p-daily-memory-hygiene" in r_hyg_py.get("reason", "") and "p-code-style" in r_hyg_py.get("reason", ""), r_hyg_py

        r_hyg_md = rsg.check_tool_call(
            {"conversationId": "conv-9c", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
             "toolCall": {"name": "write_file", "args": {"Path": r"C:\Users\louis\.gemini\antigravity\sidecar_data\daily-memory-hygiene\data\latest-hygiene.md", "Content": "# report\n"}}},
            path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
        )
        assert r_hyg_md == {}, r_hyg_md

        r_hyg_cmd = rsg.check_tool_call(
            {"conversationId": "conv-9d", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
             "toolCall": {"name": "run_command", "args": {"CommandLine": "python C:/Users/louis/.gemini/config/sidecars/daily-memory-hygiene/scan_recent_sessions.py -lookback_hours 168"}}},
            path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
        )
        assert r_hyg_cmd == {}, r_hyg_cmd

        # 10. p-md2word：写含 from docx 的 .py 脚本及 md2word/pandoc-docx 命令必须命中 p-md2word
        r_docx_py = rsg.check_tool_call(
            {"conversationId": "conv-10a", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
             "toolCall": {"name": "write_file", "args": {"Path": "md2word_ms.py", "Content": "from docx import Document\n"}}},
            path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
        )
        assert r_docx_py.get("decision") == "deny" and "p-md2word" in r_docx_py.get("reason", "") and "officecli" in r_docx_py.get("reason", ""), r_docx_py

        for idx, cmd in enumerate(["python scripts/md2word_rl.py -input rl.md -output rl.docx", "pandoc ms.md -o ms.docx"]):
            r_docx_cmd = rsg.check_tool_call(
                {"conversationId": f"conv-10-cmd-{idx}", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
                 "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
                path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
            )
            assert r_docx_cmd.get("decision") == "deny" and "p-md2word" in r_docx_cmd.get("reason", "") and "officecli" not in r_docx_cmd.get("reason", ""), (cmd, r_docx_cmd)

        # 11. officecli 精准命令拦截：officecli CLI 命中，普通含 .docx/.pptx 后缀命令不误拦
        r_oc_cli = rsg.check_tool_call(
            {"conversationId": "conv-11a", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
             "toolCall": {"name": "run_command", "args": {"CommandLine": "officecli validate ms.docx"}}},
            path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
        )
        assert r_oc_cli.get("decision") == "deny" and "officecli" in r_oc_cli.get("reason", ""), r_oc_cli

        for idx, benign_cmd in enumerate(['git -C F:/proj status -- "a.docx"', "ls *.pptx"]):
            r_oc_safe = rsg.check_tool_call(
                {"conversationId": f"conv-11-safe-{idx}", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
                 "toolCall": {"name": "run_command", "args": {"CommandLine": benign_cmd}}},
                path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
            )
            assert r_oc_safe == {}, (benign_cmd, r_oc_safe)

        # 12. p-response-letter 与 p-article-polishing 精准路径拦截，普通 README/ai-guide 不误拦
        for idx, rl_path in enumerate([
            "F:/proj/response_letter/Response_Letter_JMRT.md",
            "F:/proj/notes/rebuttal_v2.md",
        ]):
            r_rl = rsg.check_tool_call(
                {"conversationId": f"conv-12-rl-{idx}", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
                 "toolCall": {"name": "edit_file", "args": {"Path": rl_path}}},
                path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
            )
            assert r_rl.get("decision") == "deny" and "p-response-letter" in r_rl.get("reason", ""), (rl_path, r_rl)

        for idx, ms_path in enumerate([
            "F:/proj/manuscript/manuscript.md",
            "F:/proj/manuscript/supplementary_material.md",
        ]):
            r_ms = rsg.check_tool_call(
                {"conversationId": f"conv-12-ms-{idx}", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
                 "toolCall": {"name": "edit_file", "args": {"Path": ms_path}}},
                path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
            )
            assert r_ms.get("decision") == "deny" and "p-article-polishing" in r_ms.get("reason", ""), (ms_path, r_ms)

        r_md_safe = rsg.check_tool_call(
            {"conversationId": "conv-12-safe", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
             "toolCall": {"name": "write_file", "args": {"Path": "F:/proj/ai-guide/README.md", "Content": "# ok\n"}}},
            path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
        )
        assert r_md_safe == {}, r_md_safe

        # 13. test_*.py / *_test.py 豁免 content_gates（防单测夹具误拦），仍保留 p-code-style 路径门禁
        for idx, test_py in enumerate(["F:/core/codex-config/agy/hooks/test_agy_tools.py", "F:/proj/hook_test.py"]):
            r_test_py = rsg.check_tool_call(
                {"conversationId": f"conv-13-{idx}", "transcriptPath": str(path_tx), "cwd": str(path_tmp),
                 "toolCall": {"name": "write_file", "args": {
                     "Path": test_py,
                     "Content": "#SBATCH -p gpu\nfrom docx import Document\nimport matplotlib.pyplot as plt\n",
                 }}},
                path_gate=PATH_GATE, path_marker_dir=path_tmp, lpath_skill_root=lskill_root,
            )
            reason = r_test_py.get("reason", "")
            assert r_test_py.get("decision") == "deny" and "p-code-style" in reason, (test_py, r_test_py)
            assert all(sk not in reason for sk in ("p-hpc-workflow", "p-md2word", "officecli", "p-plot-figure")), (test_py, reason)

    print("✅ require_skill_agy 全部 13 项逻辑、内容门禁与压缩重置断言通过")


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


def check_compaction_restore():
    """验证 PreInvocation 压缩后全量硬回灌（skill + 按需项目规则、去重、跨多次压缩与门禁协同）。"""
    with tempfile.TemporaryDirectory() as tmp:
        path_tmp = Path(tmp)
        path_skills = path_tmp / ".gemini" / "config" / "skills"
        path_rules = path_tmp / "proj" / ".agents" / "rules"
        path_src_skills = path_tmp / "codex-config" / "skills-using" / "root"
        path_skills.mkdir(parents=True)
        path_rules.mkdir(parents=True)
        (path_src_skills / "p-fake-src").mkdir(parents=True)

        # 构造 3 个运行时 skill + 1 个上游源码 skill（应跳过）+ 2 份项目规则（1 份 model_decision + 1 份 always_on 应跳过）
        for name, body in [
            ("p-code-style", "# P Code Style\nRule A\n"),
            ("p-article-polishing", "# P Article Polishing\nRule B\n"),
            ("p-md2word", "# P MD2Word\nRule C\n"),
        ]:
            path_sk = path_skills / name
            path_sk.mkdir(parents=True)
            (path_sk / "SKILL.md").write_text(f"---\nname: {name}\n---\n{body}", encoding="utf-8")

        (path_src_skills / "p-fake-src" / "SKILL.md").write_text("# Source Only\n", encoding="utf-8")
        path_rule_md = path_rules / "writing-guide.md"
        path_rule_md.write_text(
            "---\ntrigger: model_decision\ndescription: 写作时读\n---\n# 禁词红线\n禁止使用 utilize\n",
            encoding="utf-8",
        )
        path_rule_always = path_rules / "hard-always.md"
        path_rule_always.write_text(
            "---\ntrigger: always_on\ndescription: 常驻\n---\n# 常驻红线\n",
            encoding="utf-8",
        )

        path_tx = path_tmp / "transcript.jsonl"
        path_marker_dir = path_tmp / "markers"
        path_marker_dir.mkdir()

        def mk_read(p):
            # 模拟 agy transcript.jsonl 中二次 JSON 转义的 Windows/Posix 路径
            return json.dumps({
                "type": "PLANNER_RESPONSE",
                "tool_calls": [{"name": "read_file", "args": {"Path": json.dumps(str(p))}}],
            })

        llines_pre = [
            mk_read(path_skills / "p-code-style" / "SKILL.md"),
            mk_read(path_src_skills / "p-fake-src" / "SKILL.md"),
            mk_read(path_rule_md),
            mk_read(path_rule_always),
            json.dumps({"type": "USER_INPUT", "content": "请用 /p-article-polishing 润色"}),
        ]
        path_tx.write_text("\n".join(llines_pre) + "\n", encoding="utf-8")

        dict_payload = {
            "hookEventName": "PreInvocation",
            "conversationId": "conv-restore-1",
            "transcriptPath": str(path_tx),
            "cwd": str(path_tmp / "proj"),
        }

        # 1. 未发生压缩（0 CHECKPOINT）-> 空返回，不写 marker
        assert rcc.check_pre_invocation(dict_payload, path_marker_dir=path_marker_dir, lpath_skill_root=[path_skills]) == {}

        # 2. 写入第 1 次 CHECKPOINT -> 一次性全量回灌 p-code-style、p-article-polishing 与 writing-guide.md；
        #    跳过 skills-using 源码与 always_on 规则
        cp_line = json.dumps({"type": "CHECKPOINT", "content": "# Resuming from a compaction"})
        path_tx.write_text("\n".join(llines_pre + [cp_line]) + "\n", encoding="utf-8")
        dict_out1 = rcc.check_pre_invocation(dict_payload, path_marker_dir=path_marker_dir, lpath_skill_root=[path_skills])
        lstep1 = dict_out1.get("injectSteps") or []
        assert len(lstep1) == 1, dict_out1
        msg1 = lstep1[0]["systemMessage"]["systemMessage"]
        assert "<!-- agy-compact-restore:c1 -->" in msg1, msg1
        assert "<!-- agy-compact-restored-skills: p-code-style, p-article-polishing -->" in msg1, msg1
        assert "Rule A" in msg1 and "Rule B" in msg1 and "禁止使用 utilize" in msg1, msg1
        assert "Source Only" not in msg1 and "常驻红线" not in msg1, msg1

        # 3. 同一轮压缩再次调用 PreInvocation -> 命中 marker 幂等空返回
        assert rcc.check_pre_invocation(dict_payload, path_marker_dir=path_marker_dir, lpath_skill_root=[path_skills]) == {}

        # 4. 协同 require_skill_agy：已由 compact-restore 回灌的 p-code-style 写 .py 直接放行；
        #    未加载过的 p-md2word 写含 docx 脚本照常拦 1 次
        r_allow_py = rsg.check_tool_call(
            {
                "conversationId": "conv-restore-1",
                "transcriptPath": str(path_tx),
                "cwd": str(path_tmp / "proj"),
                "toolCall": {"name": "write_file", "args": {"Path": "demo.py", "Content": "x = 1\n"}},
            },
            path_gate=PATH_GATE,
            path_marker_dir=path_marker_dir,
            lpath_skill_root=[path_skills],
        )
        assert r_allow_py == {}, r_allow_py

        r_deny_md2w = rsg.check_tool_call(
            {
                "conversationId": "conv-restore-1",
                "transcriptPath": str(path_tx),
                "cwd": str(path_tmp / "proj"),
                "toolCall": {"name": "run_command", "args": {"CommandLine": "python md2word_rl.py"}},
            },
            path_gate=PATH_GATE,
            path_marker_dir=path_marker_dir,
            lpath_skill_root=[path_skills],
        )
        assert r_deny_md2w.get("decision") == "deny" and "p-md2word" in r_deny_md2w.get("reason", ""), r_deny_md2w

        # 5. 模拟重启清空 marker，但 transcript 已有宿主注入的 SYSTEM_MESSAGE：
        #    a) compact-restore 不重复注入；b) require_skill_agy 依然放行 p-code-style
        for path_m in list(path_marker_dir.glob("agy-compact-restore-*")):
            path_m.unlink()
        sys_injected_line = json.dumps({"type": "SYSTEM_MESSAGE", "content": msg1})
        path_tx.write_text("\n".join(llines_pre + [cp_line, sys_injected_line]) + "\n", encoding="utf-8")
        assert rcc.check_pre_invocation(dict_payload, path_marker_dir=path_marker_dir, lpath_skill_root=[path_skills]) == {}
        assert rsg.check_tool_call(
            {
                "conversationId": "conv-restore-1",
                "transcriptPath": str(path_tx),
                "cwd": str(path_tmp / "proj"),
                "toolCall": {"name": "write_file", "args": {"Path": "demo2.py", "Content": "y = 2\n"}},
            },
            path_gate=PATH_GATE,
            path_marker_dir=path_marker_dir,
            lpath_skill_root=[path_skills],
        ) == {}

        # 6. 第 2 次压缩（跨轮次叠加）：c1 期间新增 p-md2word，c2 后模型先重读了 p-code-style ->
        #    c2 回灌应包含 p-article-polishing + p-md2word + writing-guide.md，跳过已重读的 p-code-style
        llines_c2 = llines_pre + [
            cp_line,
            sys_injected_line,
            mk_read(path_skills / "p-md2word" / "SKILL.md"),
            cp_line,
            mk_read(path_skills / "p-code-style" / "SKILL.md"),
        ]
        path_tx.write_text("\n".join(llines_c2) + "\n", encoding="utf-8")
        dict_out2 = rcc.check_pre_invocation(dict_payload, path_marker_dir=path_marker_dir, lpath_skill_root=[path_skills])
        msg2 = dict_out2["injectSteps"][0]["systemMessage"]["systemMessage"]
        assert "<!-- agy-compact-restore:c2 -->" in msg2, msg2
        assert "Rule B" in msg2 and "Rule C" in msg2 and "禁止使用 utilize" in msg2, msg2
        assert "Rule A" not in msg2, msg2

        # 7. CLI 入口二进制契约与 fail-open（无效 JSON 与正常空返回均 exit 0 + 空 stdout）
        path_hook = PATH_AGY_ROOT / "hooks" / "restore_compacted_context_agy.py"
        for raw_in in [b"not-json", b'{"conversationId": "empty"}']:
            p_run = subprocess.run([sys.executable, str(path_hook)], input=raw_in, capture_output=True, check=True)
            assert p_run.stdout == b"", p_run.stdout

    print("✅ restore_compacted_context_agy 全部 7 项压缩硬回灌与门禁协同断言通过")


def check_empty_stop_guard():
    with tempfile.TemporaryDirectory() as tmp:
        path_tmp = Path(tmp)
        path_tx = path_tmp / "transcript_full.jsonl"
        path_marker_dir = path_tmp / "markers"
        path_marker_dir.mkdir()

        def mk_payload(**kwargs):
            dict_base = {
                "hookEventName": "Stop",
                "conversationId": "conv-empty-1",
                "transcriptPath": str(path_tx),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
                "executionNum": 0,
                "fullyIdle": True,
            }
            dict_base.update(kwargs)
            return dict_base

        # 1. 复现真实空响应 bug（6327 output tokens 全在 thinking，content 仅 "\n"，无 tool_calls）-> 必须 continue
        llines_bug = [
            json.dumps({"step_index": 71, "type": "SYSTEM_MESSAGE", "status": "DONE", "content": "subagent done"}),
            json.dumps({
                "step_index": 72, "type": "PLANNER_RESPONSE", "status": "DONE",
                "model": "gemini-4-neon-xhigh", "output_tokens": 6327,
                "content": "\n", "thinking": "long internal plan...",
            }),
        ]
        path_tx.write_text("\n".join(llines_bug) + "\n", encoding="utf-8")
        dict_out1 = ges.check_stop_event(mk_payload(), path_marker_dir=path_marker_dir)
        assert dict_out1.get("decision") == "continue", dict_out1
        assert "step #72" in dict_out1.get("reason", "") and "6327" in dict_out1.get("reason", ""), dict_out1

        # 2. 同一 step_index 重入 -> 命中防重 marker，放行（绝不死循环）
        assert ges.check_stop_event(mk_payload(), path_marker_dir=path_marker_dir) == {}

        # 3. continuationActive=True 或 executionNum>0 -> 放行
        assert ges.check_stop_event(mk_payload(conversationId="conv-empty-2", continuationActive=True), path_marker_dir=path_marker_dir) == {}
        assert ges.check_stop_event(mk_payload(conversationId="conv-empty-3", executionNum=1), path_marker_dir=path_marker_dir) == {}

        # 4. 非 NO_TOOL_CALL（手动取消 / 报错 / 超限）-> 放行
        for reason in ["USER_CANCELED", "ERROR", "MAX_INVOCATIONS"]:
            assert ges.check_stop_event(
                mk_payload(conversationId=f"conv-r-{reason}", terminationReason=reason),
                path_marker_dir=path_marker_dir,
            ) == {}

        # 5. 合法回复（含极短等待符 "⋯" 或正常正文）-> 放行
        for idx, text in enumerate(["⋯", "\n\n⋯", "已完成。\n✓"]):
            path_tx.write_text(
                json.dumps({"step_index": 80 + idx, "type": "PLANNER_RESPONSE", "status": "DONE", "content": text}) + "\n",
                encoding="utf-8",
            )
            assert ges.check_stop_event(mk_payload(conversationId=f"conv-ok-{idx}"), path_marker_dir=path_marker_dir) == {}

        # 6. 含 tool_calls 或 status!=DONE 或非 PLANNER_RESPONSE -> 放行
        for idx, rec in enumerate([
            {"step_index": 90, "type": "PLANNER_RESPONSE", "status": "DONE", "content": "", "tool_calls": [{"name": "read_file"}]},
            {"step_index": 91, "type": "PLANNER_RESPONSE", "status": "ERROR", "content": ""},
            {"step_index": 92, "type": "GENERIC", "status": "DONE", "content": ""},
        ]):
            path_tx.write_text(json.dumps(rec) + "\n", encoding="utf-8")
            assert ges.check_stop_event(mk_payload(conversationId=f"conv-skip-{idx}"), path_marker_dir=path_marker_dir) == {}

        # 7. 大文件尾部反向分块读取（>100 KB transcript 末条空响应）-> 正确命中
        big_prefix = json.dumps({"step_index": 1, "type": "GENERIC", "status": "DONE", "content": "x" * 120000})
        empty_tail = json.dumps({"step_index": 2, "type": "PLANNER_RESPONSE", "status": "DONE", "output_tokens": 4997, "content": "  \r\n"})
        path_tx.write_text(big_prefix + "\n" + empty_tail + "\n", encoding="utf-8")
        dict_big = ges.check_stop_event(mk_payload(conversationId="conv-big"), path_marker_dir=path_marker_dir)
        assert dict_big.get("decision") == "continue" and "step #2" in dict_big.get("reason", ""), dict_big

        # 8. CLI 入口二进制契约与 fail-open（无效 JSON 与缺失 transcript 均 exit 0 + 空 stdout）
        path_hook = PATH_AGY_ROOT / "hooks" / "guard_empty_stop_agy.py"
        for raw_in in [b"not-json", b'{"terminationReason": "NO_TOOL_CALL", "transcriptPath": "/no/such/file.jsonl"}']:
            p_run = subprocess.run([sys.executable, str(path_hook)], input=raw_in, capture_output=True, check=True)
            assert p_run.stdout == b"", p_run.stdout

    print("✅ guard_empty_stop_agy 全部 8 项空响应自动续跑与防死循环断言通过")


if __name__ == "__main__":
    check_skill_gate()
    check_compaction_restore()
    check_empty_stop_guard()
    check_cli_contracts()
    check_skill_md_injection()
