---
name: p-daily-memory-hygiene
description: "ALWAYS invoke BEFORE auditing, reviewing, troubleshooting, or modifying the Windows Antigravity `daily-memory-hygiene` scheduled task — `sidecar.json`, `scan_recent_sessions.py`, `latest-hygiene.md`, `scan-batch.md`, cursor state, or its memory-extraction workflow. Do NOT inspect or edit the scheduled task without loading this skill first. Do NOT invoke for ordinary `deja` recalls or non-scheduled memory edits. 触发：复盘定时任务、复盘/检查 auto-dream 效果、昨天/今天的定时任务干得怎么样、检查自生成记忆、定时任务模型或费用不对、改 scan_recent_sessions.py、改 daily-memory-hygiene 的 sidecar.json、游标竞态、AutoDream 误报。"
---

# Daily Memory Hygiene 定时任务复盘与维护

## 关键路径与单一真源

- **运行态配置与扫描器**（仅 Windows 本机，不在 `codex-config` 托管）：
  - `C:\Users\louis\.gemini\config\sidecars\daily-memory-hygiene\sidecar.json`
  - `C:\Users\louis\.gemini\config\sidecars\daily-memory-hygiene\scan_recent_sessions.py`
- **运行产出与日志**：`C:\Users\louis\.gemini\antigravity\sidecar_data\daily-memory-hygiene\` 下的 `events\*.json`（定时与 `Run Now` 触发真源）、`logs\sidecar.log` 与 `data\{latest-hygiene.md,scan-batch.md,projects\*.md,state.json,pending-cursor.json}`
- **会话库与记忆库**：`C:\Users\louis\.gemini\antigravity\conversation_summaries.db`（同时按 `app_data_dir` 读取 `antigravity\brain\` 与 `antigravity-cli\brain\`）、`C:\Users\louis\AppData\Roaming\deja\notes.jsonl`
- **计费口径**：`F:\core\agy-quota-hub\collector\sync_usage.py`（`extract_sanitized_step(rec, "app", cid)`）+ `F:\core\agy-quota-hub\server\pricing.json`
- **本 skill 上游真源**：`F:\core\codex-config\skills-using\root\p-daily-memory-hygiene\`（Windows 全局 skill，已列 `skills-using\windows-only.txt`）；改完提交后经 `pei_ai_univ_sync.py` 同步至本机三端全局目录（`~/.gemini/config/skills/`、`~/.agents/skills/`、`~/.claude/skills/`），非 Windows 端自动跳过。

## 已定策略红线

- **触发与范围**：每天北京时间 `08:00` 触发一次（官方直调 `agentapi`；合盖休眠醒来自动补跑，关机晚起由用户在 Automations 面板手动点 `Run Now`，避开整点前 5 分钟防与定时重叠）；仅覆盖 Windows 本机 App 2.0 与 `agy` CLI（`zcm6` 与 `macmini` 侧独立不在本任务范围内）。
- **扫描、防活跃与分片**：纳入已归档会话；游标仅存本地 `state.json`，有游标时直接按 `last_scan_ts - 300s` 无缝衔接不截断（`-lookback_hours 168` 仅冷启动兜底），单批软上限 35 会话按时间正序分窗推进防长假后并发爆炸；前置排除自身 `project_id`/`SELF_TAG`、单轮自动风扇哨兵会话、末轮含 `<!-- p-learn:settled -->` 已人工闭环的 `/p-learn` 会话与缺失 transcript 的记录（中途闭环后又续聊的会话自动以闭环轮作前情锚点仅抽后续新轮，未批复的 `/p-learn` 提案照常纳入跨会话合并），自动跳过 `status != IDLE` / `not_fully_idle != 0` / 近 10 分钟冷却中会话并记入 `deferred_ids`（48h TTL 防僵尸锁死游标）；续聊会话按 `ts_max > prev_mtime + 1s` 严格提取新轮并附 1 轮不计入字节与元数据的 `[前情参考，已沉淀，勿重复提取]` 锚点；附挂 `step_count >= 10` 子代理与 `annotations/<cid>.pbtxt` 指向的 `/btw` 旁路提问；优先读 `transcript_full.jsonl` 导出 100% 无损 `U+A`（保留 `<USER_REQUEST>` 前的 `[UI文件/图片批注]` 与 `@[Quote]`，去旁白、去 `⋯`、不含 `thinking`/工具输出），按体积自动分片（单项目 `>= 20 KB` 独立成包并附 7 天纯用户原话与实读上游 Skill，小项目无损合入 `_light-projects.md`，单包超 `220 KB` 自动按会话切块）；支持 `-full_history` 全历史导出（须配独立临时 `-state_path`）。
- **模型、统一蒸馏口径与双眼把关**：主会话固定 `--model=gemini-4-neon-high`；按 `data/projects/*.md` 并发派只读 `research` 子代理（`Model="inherit"`）逐包按 `p-learn` 同一套 R1–R4 根因诊断与防线升级口径无损提取，主会话独立复核消冲突与分级落盘（不再另派第 3 遍终审子代理）；编辑 `.agents/rules/*.md` 前先 `read_file` 加载 `p-agent-doc-writing/SKILL.md`。
- **游标防竞态**：扫描轮写 `scan-batch.md`、`projects/*.md` 与 `pending-cursor.json`（含 `processed` 与 `deferred_ids`）；`-commit_cursor` 合并快照且保留 `scan-batch.md` 与 `projects/` 不覆写、不重扫 DB。
- **防胖与单点归属红线**：AutoDream 体检同时卡 **`<= 60` 行** 与 **`<= 8 KB`**（防单行硬塞长段绕过行数限制）；凡已落工作区 `.agents/rules` 或拟晋升上游 `SKILL.md`/常驻规则的条目严禁再往 `deja` 重复落盘；单条 `deja` 目标 `<= 180` 字、硬上限 `<= 220` 字（只写坑/根因/做法/适用边界，不写流水账与瞬时指标，`audit_hygiene_run.py` 自动对超 220 字标红告警）；超 `8 KB`/超 `60` 行或已过截止日的阶段性工作台规则须列入高影响清单提议瘦身或归档。
- **同桶红线**：标有 `⚠️同桶N条` 的 `deja` 笔记严禁建议或执行整桶 `deja promote --state superseded`，仅允许用户确认后单行编辑 `notes.jsonl` 并执行 `D:\software\ai\deja-vu\deja.exe index`。
- **只读复盘边界**：复盘任务默认纯只读，严禁代执行高影响待确认项、擅自改配置/笔记或在 `codex-config` 自动提交。

## 复盘流程（按需新开短会话，用完即关）

1. **跑只读审计脚本**：用 `pyforai` 执行本 skill 目录下的 `scripts/audit_hygiene_run.py`（优先读 `events/*.json` 并合并 `sidecar.log`，覆盖定时与 `Run Now`、免疫日志轮转；默认审计最近一次，指定日期加 `-date YYYY-MM-DD`，指定会话加 `-conv_id <id>`，查看完整子代理汇报加 `-show_review`）。一次获取主/多子代理模型分布、按 `USER_INPUT` 分开的「08:00 定时 / Run Now 首轮 vs 后续手动确认轮」轮数与等效费用、全部报错、窗口会话完整性、以及已改规则的 AutoDream 复检与 `notes.jsonl`/`sidecar.json` 完整性。
2. **对照原文与实盘挑刺**：读取 `latest-hygiene.md`、`scan-batch.md`（>46 KB 按 `ByteOffset` 续读）及按需抽核 `data/projects/*.md`，再实读本轮新增/修改的规则文件与 `notes.jsonl` 对应行，核查：① 自动落盘有无证据不足、过泛、重复或越界；② 跳过会话与附挂子代理有无漏捞；③ 待确认高影响项（含上游 Skill 改进建议）是否合规；④ 若用户已在原会话确认执行高影响项，一并实盘验收。
3. **精简汇报**：输出评分、执行/模型/费用摘要、落盘验收结果，以及挑出的真实问题或可优化项（编号供用户决定是否修改）；若本轮存在未批复的高影响项，顺手附一段可直接复制给原定时任务会话的建议批复文案（按既定边界微调，如截止日前暂缓大瘦身、同桶旧 `deja` 补清理等）。

## 修改脚本或配置后的必检项

- 改 `scan_recent_sessions.py` 前先加载 `p-code-style`；改完必跑 `-self_test` 及临时 `-state_path` 扫描→提交→二次提交幂等验证。
- 改 `sidecar.json` 后核验无 BOM 合法 JSON，并查看 `sidecar.log` 末尾确认调度器热重载成功、下次触发时间正常。
