---
name: p-daily-memory-hygiene
description: "ALWAYS invoke BEFORE auditing, reviewing, troubleshooting, or modifying the Windows Antigravity `daily-memory-hygiene` scheduled task — `sidecar.json`, `scan_recent_sessions.py`, `latest-hygiene.md`, `scan-batch.md`, cursor state, or its memory-extraction workflow. Do NOT inspect or edit the scheduled task without loading this skill first. Do NOT invoke for ordinary `deja` recalls or non-scheduled memory edits. 触发：复盘定时任务、昨天/今天的定时任务干得怎么样、检查自生成记忆、定时任务模型或费用不对、改 scan_recent_sessions.py、改 daily-memory-hygiene 的 sidecar.json、游标竞态、AutoDream 误报。"
---

# Daily Memory Hygiene 定时任务复盘与维护

## 关键路径与单一真源

- **运行态配置与扫描器**（仅 Windows 本机，不在 `codex-config` 托管）：
  - `C:\Users\louis\.gemini\config\sidecars\daily-memory-hygiene\sidecar.json`
  - `C:\Users\louis\.gemini\config\sidecars\daily-memory-hygiene\scan_recent_sessions.py`
- **运行产出与日志**：`C:\Users\louis\.gemini\antigravity\sidecar_data\daily-memory-hygiene\` 下的 `logs\sidecar.log` 与 `data\{latest-hygiene.md,scan-batch.md,state.json,pending-cursor.json}`
- **会话库与记忆库**：`C:\Users\louis\.gemini\antigravity\conversation_summaries.db`、`C:\Users\louis\AppData\Roaming\deja\notes.jsonl`
- **计费口径**：`F:\core\agy-quota-hub\collector\sync_usage.py`（`extract_sanitized_step(rec, "app", cid)`）+ `F:\core\agy-quota-hub\server\pricing.json`
- **本 skill 上游真源**：`F:\core\codex-config\skills-using\project\remote\implicit\p-daily-memory-hygiene\`；改完同步至 `F:\scratch\ai_agent\{.agents,.claude,.hermes}\skills\p-daily-memory-hygiene\`。

## 已定策略红线

- **扫描范围**：纳入已归档会话；不设 25 会话上限；附挂 `step_count >= 10` 子代理。
- **模型与审阅**：主会话固定 `--model=gemini-4-neon-xhigh`；非空批次落盘前固定 1 轮只读 `research` 子代理（`Model="inherit"`）独立审阅；编辑 `.agents/rules/*.md` 前先 `read_file` 加载 `p-agent-doc-writing/SKILL.md`。
- **游标防竞态**：扫描轮写 `scan-batch.md` 与 `pending-cursor.json`；`-commit_cursor` 合并快照且保留 `scan-batch.md` 不覆写、不重扫 DB。
- **同桶红线**：标有 `⚠️同桶N条` 的 `deja` 笔记严禁建议或执行整桶 `deja promote --state superseded`，仅允许用户确认后单行编辑 `notes.jsonl` 并执行 `D:\software\ai\deja-vu\deja.exe index`。
- **只读复盘边界**：复盘任务默认纯只读，严禁代执行高影响待确认项、擅自改配置/笔记或在 `codex-config` 自动提交。

## 复盘流程（按需新开短会话，用完即关）

1. **跑只读审计脚本**：用 `pyforai` 执行本 skill 目录下的 `scripts/audit_hygiene_run.py`（默认审计最近一次；指定日期加 `-date YYYY-MM-DD`，指定会话加 `-conv_id <id>`，查看完整审阅回复加 `-show_review`）。一次获取主/子代理模型分布、按 `USER_INPUT` 分开的「20:00 自动巡检首轮 vs 后续手动确认轮」轮数与等效费用（`neon-xhigh` 常规基线约 `~$3.0–3.6`/次）、全部报错、窗口会话完整性、以及已改规则的 AutoDream 复检与 `notes.jsonl`/`sidecar.json` 完整性。
2. **对照原文与实盘挑刺**：读取 `latest-hygiene.md` 与 `scan-batch.md`（>46 KB 按 `ByteOffset` 续读），再实读本轮新增/修改的规则文件与 `notes.jsonl` 对应行，核查：① 自动落盘有无证据不足、过泛、重复或越界；② 跳过会话与附挂子代理有无漏捞；③ 待确认高影响项是否合规；④ 若用户已在原会话确认执行高影响项，一并实盘验收。
3. **精简汇报**：输出评分、执行/模型/费用摘要、落盘验收结果，以及挑出的真实问题或可优化项（编号供用户决定是否修改）。

## 修改脚本或配置后的必检项

- 改 `scan_recent_sessions.py` 前先加载 `p-code-style`；改完必跑 `-self_test` 及临时 `-state_path` 扫描→提交→二次提交幂等验证。
- 改 `sidecar.json` 后核验无 BOM 合法 JSON，并查看 `sidecar.log` 末尾确认调度器热重载成功、下次触发时间正常。
