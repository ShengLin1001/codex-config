---
name: p-agent-doc-writing
description: "ALWAYS invoke BEFORE substantively writing or restructuring an agent instruction file — SKILL.md, AGENTS.md, CLAUDE.md, GEMINI.md, .claude/rules/*.md, .agents/rules/*.md. Do NOT rewrite such a file without loading this skill first. Do NOT invoke for ordinary Markdown docs, reports, or README edits. 触发：写或改 skill、调 description、调整 agent 指令分层、写 AGENTS.md/CLAUDE.md/.agents/rules 规则。"
---

# Agent 指令编写

## 核心原则

- 只保留会改变 agent 决策的规则、流程、边界和陷阱；低频排障与一次性纠偏留给记忆工具（有 `deja` 用 `deja`，否则用 agent 自带记忆），仅跨会话重复（≥2 次）或硬红线且无法现查的约定才写入静态规则，并放入最小作用域。
- 一个含义只写一次；能从代码、配置、命令或 `--help` 直接查到的信息（如硬件参数、软件小版本号）不重复缓存。
- 区分始终进入上下文的路由文字与按需读取的正文，前者尤其要短。
- 使用正向、明确、可验证的要求；绝对规则只用于真实风险或固定约定。
- **防穿透与防稀释架构红线**：① 若体系含依赖无规则污染盲读的 subagent（如盲审评测），严禁将细节词表或风格偏好设 `trigger: always_on`（须降级为 `model_decision`）；② 超 30 KB 巨型 Skill 存在显著注意力稀释，机械格式与词表检查须下沉确定性校验脚本而非在正文堆砌散文。

## 编写流程

1. 先读取目标文件、上层指令和相邻文档，找出重复、冲突与实际适用范围。
2. 为每条内容判断层级：所有任务都需要的放上层；特定任务才需要的放 skill；少数分支才需要的放 `references/`。
3. `description` 是唯一的路由入口，按下面这套写（实测祈使句 vs 描述句差距很大）：
   - **只用 `description` 一个字段**。Codex 官方 skill-creator 明确只允许 `name` + `description`
     （"Do not include any other fields"）；`when_to_use` 只有 Claude Code 认，拆开就不可移植。
   - 骨架用英文祈使句 + 否定约束：必须先加载的写 `ALWAYS invoke BEFORE <动作>. Do NOT <动作>
     without loading this skill first.`；容易误触发的写 `Use ONLY when …. Do NOT invoke for <反例>.`
   - **触发词用中文**，因为 PJ 是用中文提需求的，匹配的是他实际会说的话。
   - 显式覆盖"改已有代码 / 小修一处"——实测漏调用几乎全在这一类，只写 writing 会漏掉 editing。
   - 不罗列同义词或完整流程；正文才写流程。
4. 正文保留关键步骤、完成条件和易错点；删除工作日志、一次性修复、背景科普和泛化建议。
5. 只有在内容确实需要按分支加载时才拆分引用文件；不要创建占位目录或附加 README。
6. 检查名称、路径、交叉引用和调用策略。**仅显式调用**的 skill 只设一处：`agents/openai.yaml` 的
   `policy.allow_implicit_invocation: false`；project 下的 skill 还要放进 `<域>/explicit/`。
   - Codex 直接认这个开关。Claude Code 由 `pei_ai_univ_reinstall -hook` 读它，在 settings.json 写
     `skillOverrides: user-invocable-only`——不加 `-hook` 重装，Claude Code 侧就不生效。agy 由
     `agy/install_agy.py` 同步 `~/.gemini/config/skills` 安装副本时读它，只往副本 `SKILL.md` 注入
     `disable-model-invocation: true`（不改上游 `SKILL.md`）。
   - **不要**在上游 `SKILL.md` 加 `disable-model-invocation: true`：与 `openai.yaml` 重复，
     以后放开 `openai.yaml` 时它还会单方面锁住 Claude Code / agy。只靠 `Use ONLY when …` 是软约束。
   - 生效后 Claude Code 和 agy 都只能由用户输入 `/<name>` 调用，自然语言点名不会加载。正文 `## 触发条件`
     写明 `/<name>`（Claude Code / agy）和 `$<name>`（Codex）。
   - 被 hook（`gate.json`）强制要求加载、或被其他 skill 指名先加载的 skill 不能设成显式，
     否则模型无法加载，流程会卡死。
7. 新建 skill 时，先问用户要隐式还是显式调用。选隐式的，再看它有没有确定的触发动作：写特定类型的文件、
   跑特定命令、调特定 MCP 工具。有的话，给出 `codex-config/claude/hooks/gate.json` 里要加的那一行
   （`gates` / `command_gates` / `tool_gates`），并说明会误拦什么，由用户决定加不加；只靠意图触发的
   不加 hook（关键词匹配会降低触发率）。加了的话，同步改 `test_require_skill.py`；工具名前缀还要并进
   `install_hook.py` 的 `MATCHER`，再跑 `install_hook.py -global` 安装。

完成时确认：路由准确、正文自包含、没有重复规则，且删去任一句都不会损失关键决策信息。
