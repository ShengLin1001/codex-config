---
name: p-learn
description: "Use ONLY when the user asks to audit, reflect on, or distill reusable lessons, rules, skills, or recurring-mistake fixes from the current working session (or specified past sessions), including checking file annotations, prompts, or side questions (/btw). Do NOT invoke for ordinary progress summaries, session handoffs (p-handoff), auditing/editing the daily-memory-hygiene scheduled task (p-daily-memory-hygiene), or a direct single-fact 'remember X' request. 触发：提炼/沉淀这个 session 的经验、审视有没有可写进 rule 或 skill 的、查查批注/提示词/旁路提问、为什么一直反复犯错、会话复盘沉淀、/p-learn。"
---

# 会话经验蒸馏与防回归固化（`p-learn`）

本 skill 定义**唯一的统一会话蒸馏标准（R1–R4 根因诊断 + 防线升级 + 五路分流 + 防胖单点红线）**，以两种模式运行：
- **即时深度模式（本 skill 直接触发，跨三端/三客户端）**：针对当前会话或指定交接链，叠加 Git 批注快照、`CHECKPOINT` 驱逐与报错时间线做当场解剖。
- **定时集中模式（Windows 08:00 `daily-memory-hygiene` 后台任务）**：按同一套 R1–R4 口径跨项目批量蒸馏（`p-daily-memory-hygiene` 仅用于运维和质检该定时任务本身）。

> **审批覆写**：即时手动调用本 skill 时覆写日常“低风险直写”策略——所有拟改动（含 `deja` 与已有项目规则追加）统一先出单张审批表，等用户勾批后一次性落盘。

## 1. 分档取证（严禁凭压缩记忆自评）

- **快路径**：短会话、未经历 `CHECKPOINT`/压缩、无 `/btw` 旁路与历史批注快照，且无“反复犯错”诉求 → 主会话直接对照工作区规则、相关 Skill 与 `deja(mode="recall")` 出审批表。
- **深路径**（满足任一：经历 `CHECKPOINT`/压缩、含 `/btw` 或文件批注、用户指出反复犯错/要求深审、或跨多会话）：
  1. 运行本 skill 目录下的只读脚本 `scripts/dump_session_evidence.py`（输出至会话 `scratch/` 或系统临时目录，绝不污染业务仓库）。
     - Antigravity 自动读 `ANTIGRAVITY_ROOT_CONVERSATION_ID` / `ANTIGRAVITY_CONVERSATION_ID` 与 `ANTIGRAVITY_APP_DATA_DIR`，一次拉齐：压缩驱逐与工具报错时间线、无损 `U+A`（保留 `<USER_REQUEST>` 前的 UI 文件/图片批注与 `@[Quote]`）、`annotations/<cid>.pbtxt` 指向的 `/btw` 旁路、附挂子代理汇报与已读规则、时间窗 `git log` 行内批注全文摘录。支持 `-cid id1,id2` 串查交接链。
     - Claude Code / Codex：显式传 `-transcript <path>` 走轻量解析，未传时优雅降级为当前上下文 + `git log` + `deja`，并在报告明示“本端无持久化 `/btw` 日志”。
  2. 支持子代理的端，**主会话不读大包**，派 **1 只只读 `research` 子代理**通读证据包与相关规则/上游 Skill 做冷眼高召回提炼；主会话收初稿后负责**审阅补漏（补近期未落盘口头约定）、现盘核验去重与调准落点**，**严禁无硬证据（现盘行号或提交哈希）静默否决子代理标出的反复犯错/防线升级项**——凡建议不加的条目须附证据列入「丢弃/已解决」栏交用户裁决（不支持子代理的端由主会话逐条对照证据包核查）。
  3. 证据包列出触达过的特殊文件（`.docx`/`.pptx`/`.pdf`/`inbox.md` 等）且与痛点相关时，按需定向补读。

## 2. 四类根因诊断与防线升级（禁止无脑加规则）

对每条候选问题先用 `deja(mode="recall")` 核验是否跨会话复发（`≥2 次`；无 `deja` MCP 的端如 `zcm6` 回落 `deja` CLI 或明示跳过查重），再严格归入一类：

1. **R1 缺失**：现有规则/Skill/`deja` 确实未写 → 按最小作用域落盘。
2. **R2 送达失效**：早就写了但未生效（`description` 漏触发、`CHECKPOINT` 压缩后被清出未重读、委派子代理未透传、或写错在相邻 Skill）→ 修触发词、补子代理透传规范、改 `always_on` 或接入 `gate.json`，**绝不重复抄写同一条规则**。
3. **R3 执行失效**：读到了仍反复犯（规则太胖注意力稀释、措辞抽象或属模型机械弱项）→ **优先升级确定性防线**（`gate.json` 拦截、Skill 内置校验脚本、交付前硬检查命令）；无法脚本化时先删旧话腾注意力预算，再改写为可核验检查动作。
4. **R4 冲突 / 过期**：多处规则打架或旧 `deja` 误导 → 合并删旧、提议标 `superseded`/`rejected`（`⚠️同桶N条` 禁整桶操作，须单行编辑 `notes.jsonl` + `deja index`）。

## 3. 单表五路审批 → 闭环落盘

1. 输出单张紧凑编号表（深路径显式标出来源：**子代理提炼** / **主会话补漏** / **建议丢弃或已解决[附证据]**）：
   `编号 | 现象与原文/批注证据 | 复发与根因 (R1–R4) | 拟落点 | 精确改法（含删旧/配对项）`
2. 五路分流与硬红线：
   - **丢弃**：一次性任务细节或已解决的偶发操作（显式列出不记理由，防规则膨胀）。
   - **`deja` 记忆**：低频坑或环境事实（目标 `<= 200` 字、硬上限 `<= 260` 字；引用已有规则或脚本优先写文件名，不贴冗长绝对路径；拟落 `deja` 前**必须**跑 `deja(mode="recall")` 查重，证据包仅含近期末段索引，无 `deja` MCP 的端明示跳过；**单点归属**：已落规则或 Skill 严禁重复写 `deja`）。
   - **项目规则**：`<workspace>/.agents/rules/*.md` 或项目 `AGENTS.md`，严守 `<= 60` 行且 `<= 8 KB`（超限同步提议删旧/拆分）；注意 `agy` 向上发现遇嵌套 `.git` 即止。
   - **上游 Skill / 全局规则**：**一律改单一真源 `F:\core\codex-config\`（`zcm6`：`~/mysoft/pei/codex-config`），严禁直改 `~/.gemini/config/` / `~/.claude/skills/` / `~/.agents/skills/` 副本**；进常驻规则须过晋升三门槛（跨会话 ≥2 次或红线、不可 1 秒现查、最小作用域）。
   - **确定性防线**：`gate.json` 门禁、校验脚本或交付前强制检查命令。
3. 等用户逐项勾批后再执行：若用户延迟数小时后才批复，动手前先核对 `latest-hygiene.md` 修改时间与 `codex-config` 近 3 笔 `git log`，已被定时任务合并落地的项直接跳过防并发冲突；改指令文件前加载 `p-agent-doc-writing`，改脚本/代码前加载 `p-code-style`；涉及 `codex-config` 时最后按用户指示提交并跑 `pei_ai_univ_sync.py` 同步多端。全部批复项落盘验收完成后，在终回复 Fuyu 状态灯（`✓`/`↩`）的**上一行独占一整行**附 `<!-- p-learn:settled -->`（不加反引号、不在代码块内；跨会话 `-cid id1,id2` 串查闭环时附短 ID，如 `<!-- p-learn:settled:id1,id2 -->`），供 `daily-memory-hygiene` 精准跳过已闭环旧轮。
