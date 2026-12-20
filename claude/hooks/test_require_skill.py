#!/usr/bin/env python3
"""require_skill.py 的自检。跑法：codexpy test_require_skill.py"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

PATH_HOOK = Path(__file__).resolve().parent / "require_skill.py"
PATH_TMP = Path(tempfile.mkdtemp(prefix="skillgate-test-"))
# 假 home：gate.json 里的 skill 都算"已安装"，officecli 例外，留给用例 23 测"未装不拦"。
PATH_HOME = PATH_TMP / "home"
for _skill in ["p-code-style", "p-plot-figure", "p-agent-doc-writing", "p-git-commit",
               "p-windows-desktop", "p-article-latex", "p-android-phone",
               "p-edge-browser", "p-hpc-workflow", "p-daily-memory-hygiene", "p-md2word",
               "p-response-letter", "p-article-polishing"]:
    (PATH_HOME / ".claude" / "skills" / _skill).mkdir(parents=True)


def run_hook(tool_name, path_target, session_id, transcript="", command="",
             content="", new_string="", path_home=PATH_HOME):
    """跑一次 hook，返回 (returncode, stderr)。TEMP 指到临时目录，别污染真 marker。"""
    path_transcript = ""
    if transcript:
        path_transcript = PATH_TMP / f"{session_id}.jsonl"
        path_transcript.write_text(transcript, encoding="utf-8")
    if command:
        tool_input = {"command": command}
    elif tool_name == "Edit":
        tool_input = {"file_path": str(path_target), "old_string": "x", "new_string": new_string}
    else:
        tool_input = {"file_path": str(path_target)}
        if content:
            tool_input["content"] = content
    payload = json.dumps({
        "tool_name": tool_name,
        "tool_input": tool_input,
        "session_id": session_id,
        "transcript_path": str(path_transcript),
    })
    proc = subprocess.run([sys.executable, str(PATH_HOOK)], input=payload,
                          capture_output=True, text=True, encoding="utf-8",
                          env={"TEMP": str(PATH_TMP), "SystemRoot": "C:\\Windows",
                               "HOME": str(path_home), "USERPROFILE": str(path_home)})
    return proc.returncode, (proc.stderr or "").strip()


### ================ main ================

# 1. 受管后缀 + 未加载 + 无 marker → 拦
code, err = run_hook("Write", r"C:\x\batch_stat.py", "s1")
assert code == 2, (code, err)
assert "p-code-style" in err, err
print(f"✅ 首次写 .py 被拦：{err[:60]}")

# 2. 同会话再写一次 → 放行（two-try，不死循环）
code, err = run_hook("Write", r"C:\x\other.py", "s1")
assert code == 0, (code, err)
print("✅ 同会话第二次放行（marker 生效）")

# 3. 不在规则表里的文件 → 放行
code, err = run_hook("Write", r"C:\x\notes.txt", "s2")
assert code == 0, (code, err)
print("✅ .txt 不受管，放行")

# 4. transcript 里已有真实 Skill 调用 → 放行
code, err = run_hook("Write", r"C:\x\a.py", "s3",
                     transcript='{"message":{"content":[{"type":"tool_use",'
                                '"name":"Skill","input":{"skill":"p-code-style"}}]}}\n')
assert code == 0, (code, err)
print("✅ skill 已加载，放行")

# 5. 只出现 skill 名（启动清单那种）不算调用 → 仍然拦。审计报告踩过的假阳性。
code, err = run_hook("Write", r"C:\x\b.py", "s4",
                     transcript='{"skills":["p-code-style","p-plot-figure"]}\n')
assert code == 2, (code, err)
print("✅ 光有 skill 名不算调用，仍然拦")

# 6. SKILL.md / .agents/rules / AGENTS_windows / agy/rules 命中 p-agent-doc-writing
for idx, doc_path in enumerate([
    r"C:\x\skills\foo\SKILL.md",
    ".agents/rules/foo.md",
    "F:/core/codex-config/codex/AGENTS_windows.md",
    "agy/rules/windows/windows-env-and-tools.md",
]):
    code, err = run_hook("Write", doc_path, f"s5-{idx}")
    assert code == 2 and "p-agent-doc-writing" in err, (doc_path, code, err)
print("✅ SKILL.md / .agents/rules / AGENTS_windows / agy/rules 命中 p-agent-doc-writing")

# 7. heredoc 写 .py → 拦
code, err = run_hook("Bash", "", "s6", command="cat > batch.py <<'EOF'\nprint(1)\nEOF")
assert code == 2 and "batch.py" in err, (code, err)
print("✅ heredoc 重定向写 .py 被拦")

# 8. sed -i 改 .py → 拦
code, err = run_hook("Bash", "", "s7", command="sed -i 's/a/b/' scripts/run.py")
assert code == 2 and "run.py" in err, (code, err)
print("✅ sed -i 改 .py 被拦")

# 9. tee -a 追加 .sh → 拦
code, err = run_hook("Bash", "", "s8", command="echo hi | tee -a collect.sh")
assert code == 2, (code, err)
print("✅ tee -a 写 .sh 被拦")

# 10. 只读命令带 .py 路径 + 2>/dev/null → 放行
code, err = run_hook("Bash", "", "s9",
                     command='grep -n "def" scripts/run.py 2>/dev/null | head -5')
assert code == 0, (code, err)
print("✅ 只读 grep（含 2>/dev/null 与 .py 路径）不误拦")

# 11. 重定向到非受管文件 → 放行
code, err = run_hook("Bash", "", "s10", command="ls -la > out.txt")
assert code == 0, (code, err)
print("✅ 重定向到 .txt 不受管，放行")

# 12. python -c 写普通文件扒不到目标 → 放行（已知天花板）
code, err = run_hook("Bash", "", "s11",
                     command="""python -c "open('gen.py','w').write('x')" """)
assert code == 0, (code, err)
print("✅ python -c 写文件扒不到（已知天花板）")

# 13. config.py / probe.py 不含绘图 import → 只要 p-code-style，不误判为绘图
for idx, path_nonplot in enumerate(["F:/x/codex-config/config.py", "F:/x/codex-config/probe.py"]):
    code, err = run_hook("Write", path_nonplot, f"s12-{idx}", content="CFG = {'a': 1}\n")
    assert code == 2 and "p-code-style" in err and "p-plot-figure" not in err, (path_nonplot, code, err)
print("✅ config.py / probe.py 不误判为绘图")

# 14. 内容特征门禁：物理量命名的绘图脚本（matplotlib / mymetal.universal.plot）与 Edit 已有绘图脚本均命中 p-plot-figure
code, err = run_hook("Write", "F:/x/annni_kappa.py", "s13a",
                     content="import matplotlib.pyplot as plt\nplt.plot([1,2])\n")
assert code == 2 and "p-plot-figure" in err, (code, err)
code, err = run_hook("Write", "F:/x/fig1_dataset.py", "s13b",
                     content="from mymetal.universal.plot.plot import my_plot\n")
assert code == 2 and "p-plot-figure" in err, (code, err)
path_existing_plot = PATH_TMP / "gsfe_analysis.py"
path_existing_plot.write_text("import matplotlib.pyplot as plt\nx = 1\n", encoding="utf-8")
code, err = run_hook("Edit", str(path_existing_plot), "s13c", new_string="x = 2")
assert code == 2 and "p-plot-figure" in err, (code, err)
print("✅ content_gates 命中 annni_kappa.py / fig1_dataset.py 及 Edit 已有 matplotlib 脚本")

# 15. git commit 与 git -C <dir> commit 未加载 p-git-commit → 拦
code, err = run_hook("Bash", "", "s14a", command='git add -A && git commit -m "feat: x"')
assert code == 2 and "p-git-commit" in err, (code, err)
code, err = run_hook("Bash", "", "s14b", command='git -C F:/core/codex-config commit -m "feat: x"')
assert code == 2 and "p-git-commit" in err, (code, err)
print("✅ git commit 与 git -C <dir> commit 均命中 p-git-commit")

# 16. 已加载 p-git-commit → 放行
code, err = run_hook("Bash", "", "s15", command="git commit -m 'x'",
                     transcript='{"name":"Skill","input":{"skill":"p-git-commit"}}\n')
assert code == 0, (code, err)
print("✅ p-git-commit 已加载，git commit 放行")

# 17. git status / git log / git push / cat ~/.ssh/config 不拦
for idx, safe_cmd in enumerate(["git log --oneline -5", "git push", "cat ~/.ssh/config", "echo pei_ssh_univ_pc_detach.ps1"]):
    code, err = run_hook("Bash", "", f"s16-{idx}", command=safe_cmd)
    assert code == 0, (safe_cmd, code, err)
print("✅ git log / git push / cat ~/.ssh/config 不误拦")

# 18. marker 按 skill 分开：写 .py 拦掉后，同会话 git commit 仍要拦
code, err = run_hook("Write", r"C:\x\a.py", "s17")
assert code == 2 and "p-code-style" in err, (code, err)
code, err = run_hook("Bash", "", "s17", command="git commit -m 'x'")
assert code == 2 and "p-git-commit" in err, (code, err)
print("✅ marker 按 skill 分开，两道门互不吃额度")

# 19. windows-mcp 调用未加载 p-windows-desktop → 拦
code, err = run_hook("mcp__windows-mcp__Click", "", "s18")
assert code == 2 and "p-windows-desktop" in err and "mcp__windows-mcp__Click" in err, (code, err)
print("✅ windows-mcp 调用未加载 p-windows-desktop 被拦")

# 20. playwright MCP 命中 p-edge-browser；未受管 MCP 放行
code, err = run_hook("mcp__windows-mcp__Screenshot", "", "s19",
                     transcript='{"name":"Skill","input":{"skill":"p-windows-desktop"}}\n')
assert code == 0, (code, err)
code, err = run_hook("mcp__playwright__browser_click", "", "s20a")
assert code == 2 and "p-edge-browser" in err, (code, err)
code, err = run_hook("mcp__deja__deja", "", "s20b")
assert code == 0, (code, err)
print("✅ playwright 命中 p-edge-browser，其他未受管 MCP 放行")

# 20b. mobile-mcp 与 adb 命令均命中 p-android-phone
code, err = run_hook("mcp__mobile-mcp__mobile_take_screenshot", "", "s20c")
assert code == 2 and "p-android-phone" in err, (code, err)
code, err = run_hook("Bash", "", "s20d", command="adb devices")
assert code == 2 and "p-android-phone" in err, (code, err)
code, err = run_hook("Bash", "", "s20e", command="D:/sdk/platform-tools/adb.exe shell ls")
assert code == 2 and "p-android-phone" in err, (code, err)
print("✅ mobile-mcp 与 adb 命令命中 p-android-phone")

# 21. 写 .tex / 跑 xelatex 未加载 p-article-latex → 拦
code, err = run_hook("Write", "F:/x/manuscript/main.tex", "s21")
assert code == 2 and "p-article-latex" in err, (code, err)
code, err = run_hook("Bash", "", "s22", command="cd paper && latexmk -xelatex main.tex")
assert code == 2 and "p-article-latex" in err, (code, err)
print("✅ .tex / latexmk 命中 p-article-latex")

# 22. officecli：写含 from pptx 的 .py / python-pptx / officecli CLI / 写 .docx 均命中；普通只读/git 命令含 .docx/.pptx 不误拦
PATH_HOME_OFFICE = PATH_TMP / "home-office"
for _sk in ["officecli", "p-code-style", "p-plot-figure"]:
    (PATH_HOME_OFFICE / ".claude" / "skills" / _sk).mkdir(parents=True)
code, err = run_hook("Write", "F:/x/draw_fig11.py", "s23a", path_home=PATH_HOME_OFFICE,
                     content="from pptx import Presentation\n")
assert code == 2 and "officecli" in err and "p-plot-figure" not in err, (code, err)
code, err = run_hook("Bash", "", "s23b", path_home=PATH_HOME_OFFICE,
                     command='python -c "from pptx import Presentation; Presentation(\'deck.pptx\')"')
assert code == 2 and "officecli" in err, (code, err)
code, err = run_hook("Bash", "", "s23c", path_home=PATH_HOME_OFFICE,
                     command="officecli validate report.docx")
assert code == 2 and "officecli" in err, (code, err)
for idx, benign_cmd in enumerate([
    "ls *.pptx",
    'git -C F:/proj log -n 3 -- "report.docx"',
    'Select-String -Path a.md -Pattern "\\.docx|\\.pptx"',
]):
    code, err = run_hook("Bash", "", f"s23-safe-{idx}", path_home=PATH_HOME_OFFICE, command=benign_cmd)
    assert code == 0, (benign_cmd, code, err)
code, err = run_hook("Write", "F:/x/report.docx", "s24", path_home=PATH_HOME_OFFICE)
assert code == 2 and "officecli" in err, (code, err)
print("✅ draw_fig11.py(pptx) / python-pptx / officecli CLI / 写 .docx 命中 officecli，普通含后缀命令不误拦")

# 23. 没装 officecli（zcm6 情形）→ 不拦
code, err = run_hook("Bash", "", "s25", command="python edit.py deck.pptx")
assert code == 0, (code, err)
print("✅ 未安装的 skill 不拦")

# 24. p-hpc-workflow：裸 ssh/scp/rsync、大小写无关命令、写 run.sh(#SBATCH) 与 Python 提交脚本均命中
for idx, cmd in enumerate([
    'ssh zcm6 "squeue -u $USER"',
    'SSH new-cluster "sinfo"',
    'ssh.exe -o BatchMode=yes nc-n40 "sinfo"',
    'scp data.tar nc-n40:~/run/',
    'rsync -az a/ BSCC-A8:b/',
    'pei_slurm_univ_sbatch_retry sub.vasp',
]):
    code, err = run_hook("Bash", "", f"s26-{idx}", command=cmd)
    assert code == 2 and "p-hpc-workflow" in err, (cmd, code, err)
code, err = run_hook("Write", "F:/work/run.sh", "s27a", content="#!/bin/bash\n#SBATCH -p gpu_4090\n")
assert code == 2 and "p-hpc-workflow" in err and "p-code-style" in err, (code, err)
code, err = run_hook("Write", "F:/work/stage_and_submit.py", "s27b",
                     content="cmd = 'pei_slurm_univ_sbatch_retry sub.vasp'\n")
assert code == 2 and "p-hpc-workflow" in err and "p-code-style" in err, (code, err)
print("✅ 裸 ssh/scp/rsync、#SBATCH 脚本与含 pei_slurm_ 的 .py 命中 p-hpc-workflow")

# 25. 压缩边界重置：compact_boundary 后未挂回 invoked_skills 则重拦；挂回 invoked_skills 则放行
tx_dropped = (
    '{"name":"Skill","input":{"skill":"p-code-style"}}\n'
    '{"type":"system","subtype":"compact_boundary"}\n'
)
code, err = run_hook("Write", r"C:\x\post_compact.py", "s28a", transcript=tx_dropped)
assert code == 2 and "p-code-style" in err, (code, err)
tx_reattached = tx_dropped + json.dumps({
    "type": "attachment",
    "attachment": {"type": "invoked_skills", "skills": [{"name": "p-code-style", "content": "..."}]},
}) + "\n"
code, err = run_hook("Write", r"C:\x\post_compact2.py", "s28b", transcript=tx_reattached)
assert code == 0, (code, err)
print("✅ compact_boundary 重置门禁生效，且识别 Claude Code 原生 invoked_skills 挂回")

# 26. p-daily-memory-hygiene：改 sidecar.json / scan_recent_sessions.py 命中；写 latest-hygiene.md 或执行扫描脚本放行（防定时任务自锁）
code, err = run_hook("Edit", r"C:\Users\louis\.gemini\config\sidecars\daily-memory-hygiene\sidecar.json", "s29a")
assert code == 2 and "p-daily-memory-hygiene" in err, (code, err)
code, err = run_hook("Write", r"C:\Users\louis\.gemini\config\sidecars\daily-memory-hygiene\scan_recent_sessions.py", "s29b")
assert code == 2 and "p-daily-memory-hygiene" in err and "p-code-style" in err, (code, err)
code, err = run_hook("Write", r"C:\Users\louis\.gemini\antigravity\sidecar_data\daily-memory-hygiene\data\latest-hygiene.md", "s29c")
assert code == 0, (code, err)
code, err = run_hook("Bash", "", "s29d",
                     command="python C:/Users/louis/.gemini/config/sidecars/daily-memory-hygiene/scan_recent_sessions.py -lookback_hours 168")
assert code == 0, (code, err)
print("✅ p-daily-memory-hygiene 仅拦 sidecar.json/scan_recent_sessions.py 写入，放行 latest-hygiene.md 与定时扫描")

# 27. p-md2word：写含 from docx/import docx 的 .py 脚本及 md2word/pandoc-docx 命令命中；from pptx 不误拦 p-md2word
code, err = run_hook("Write", "F:/x/export_ms.py", "s30a", content="from docx import Document\n")
assert code == 2 and "p-md2word" in err and "p-code-style" in err, (code, err)
code, err = run_hook("Write", "F:/x/draw_slide.py", "s30b", content="from pptx import Presentation\n")
assert code == 2 and "p-md2word" not in err, (code, err)
code, err = run_hook("Bash", "", "s30c", command="python scripts/md2word_manuscript.py -input a.md -output b.docx")
assert code == 2 and "p-md2word" in err, (code, err)
code, err = run_hook("Bash", "", "s30d", command="pandoc paper.md -o paper.docx")
assert code == 2 and "p-md2word" in err, (code, err)
print("✅ p-md2word 命中 from docx 脚本与 md2word/pandoc-docx 命令，from pptx 不误拦")

# 28. p-response-letter 与 p-article-polishing：精准路径命中，普通 ai-guide/README 不误拦
for idx, rl_path in enumerate([
    "F:/x/20261203_jmrt_review/response_letter/Response_Letter_JMRT.md",
    "F:/x/rebuttal_round2.md",
]):
    code, err = run_hook("Edit", rl_path, f"s31-rl-{idx}")
    assert code == 2 and "p-response-letter" in err and "p-article-polishing" not in err, (rl_path, code, err)
for idx, ms_path in enumerate([
    "F:/x/20261203_jmrt_review/manuscript/manuscript.md",
    "F:/x/20261203_jmrt_review/manuscript/supplementary_material.md",
]):
    code, err = run_hook("Edit", ms_path, f"s31-ms-{idx}")
    assert code == 2 and "p-article-polishing" in err and "p-response-letter" not in err, (ms_path, code, err)
for idx, safe_md in enumerate(["F:/x/ai-guide/README.md", "F:/x/ai-guide/20261220-01-agy-notes.md"]):
    code, err = run_hook("Write", safe_md, f"s31-safe-{idx}")
    assert code == 0, (safe_md, code, err)
print("✅ p-response-letter 与 p-article-polishing 精准路径门禁生效，普通 .md 不误拦")

# 29. 单测脚本（test_*.py / *_test.py）豁免 content_gates，但仍走 p-code-style 路径门禁
for idx, test_py in enumerate(["F:/core/codex-config/claude/hooks/test_require_skill.py", "F:/proj/parser_test.py"]):
    code, err = run_hook(
        "Write",
        test_py,
        f"s32-{idx}",
        content="#!/bin/bash\n#SBATCH -p gpu\nfrom docx import Document\nimport matplotlib.pyplot as plt\n",
    )
    assert code == 2 and "p-code-style" in err, (test_py, code, err)
    assert all(sk not in err for sk in ("p-hpc-workflow", "p-md2word", "officecli", "p-plot-figure")), (test_py, err)
print("✅ test_*.py / *_test.py 豁免 content_gates（仍保留 p-code-style）")

print("🎉 29/29 通过")
### to here
