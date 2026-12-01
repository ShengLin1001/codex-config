# Mac jun 迁移核验、上游修正与 agy 自生成记忆修复交付报告

- **日期**：2026-12-01（America/Los_Angeles）
- **执行**：Claude Code（Mac），经 ssh 远程操作 Windows（`winshop`）
- **关联**：同目录 `20261201-01-agy-mac-jun-claude-migration-delivery.md`（agy 的迁移交付，本报告第 1 节是对它的核验）
- **本仓库提交**：`6ea7221`（提交 Windows 上已有的 `p-ppt-academic` 改动，非本次产出）、`5ed6ad1`、`847ba01`，以及归档本报告的提交

---

## 1. Mac jun 迁移核验

### 1.1 加载实测

在三个目录各开一个全新无头会话（Claude Code 2.1.333），让模型列出上下文中的指令文件、p-* skill 与 agent：

| 项 | `temp/ai_claude`、`core/graduate_thesis`（已挂软链） | `jun/temp`（未挂软链，对照） |
| --- | --- | --- |
| `jun/CLAUDE.md` + 4 条 rules | ✅ | ✅ |
| 14 个 skill | ✅ 6 个自动 + 8 个仅 `/` 调用 | ⚠️ 14 个全部自动（`skillOverrides` 未生效） |
| 2 个 agent | ✅ | ✅ |
| PreToolUse hook、`permissions.deny` | ✅（会话内实际拦截过一次） | ❌（`settings.json` 不向上继承） |

### 1.2 内容一致性

- 14 个 skill 与 `skills-using/root/` 去 CR 后逐字节一致，只缺按约定不迁的 `p-article-polishing/ref/` 5 份 PDF。
- agents、rules 的改动与 agy 报告 §2 所述一致；`jun/CLAUDE.md` 对 `AGENTS_windows.md` 通用段的摘录无遗漏。
- 全部 UTF-8，无 BOM、无 CRLF；`~/.claude/` 未被改动。

### 1.3 发现的问题

1. 迁移过程中启动的会话可能没加载 `jun/CLAUDE.md`（执行本次核验的会话即如此），新开会话正常。迁移后应重开会话。
2. 新工作区必须运行 `jun/link-claude.sh`，否则 hook、deny、`skillOverrides` 全部失效，8 个显式 skill 会被自动触发。
3. 整个 `.claude` 软链意味着共享：在任一工作区"始终允许"写下的 `settings.local.json`、用 `/agents` 新建的项目 agent 都会落进 `jun/.claude`。
4. `command_gates` 按整条命令匹配，只读命令里出现 `xelatex`、`git commit` 等字样也会被拦一次（每会话每个 skill 一次）。
5. agy 报告的小出入：§3 称"无残留 deja/PowerShell"，实际 3 处 skill 参考文件仍有（见第 2 节，已修）；§1 称 rules/agents 向上查找"不可靠"偏保守，非 git 目录实测可加载，不影响结论。

---

## 2. 上游措辞修正（`5ed6ad1`）

| 文件 | 改动 |
| --- | --- |
| `skills-using/root/p-agent-doc-writing/SKILL.md` | "留给 `deja`" → "留给记忆工具（有 `deja` 用 `deja`，否则用 agent 自带记忆）" |
| `skills-using/root/p-article-polishing/references/corpus.md` | PowerShell + Windows 绝对路径 → 双平台 bash 写法，`<python>` 注明两端解释器（脚本只依赖标准库） |
| `skills-using/root/p-article-latex/references/journal-switch.md` | `Compress-Archive` 一条加"Windows 上"限定 |
| `claude/agents/p-reviewer.md` | `(use p-code-review)` → 注明它是用户手动 `/p-code-review` 调用的 skill（仅显式 skill，不是 agent） |

Mac `jun/.claude/` 中对应副本已同步修改。未做：给 Mac `compaction-policy.md` 补"规则准入"。这条原则已写在 `p-agent-doc-writing` 的核心原则里，且 hook 在写规则文件前会强制加载该 skill，再写一遍违反"一个含义只写一次"。

---

## 3. 仓库同步与 Windows 重装

- **Mac 克隆**：`~/Desktop/projects/jun/core/codex-config`，已挂 `jun/.claude` 软链（`.claude` 已写入 `.git/info/exclude`）。
- **推送路径**：Mac 上的 gh 账号对本仓库只有 READ 权限。流程为：Mac 本地提交 → Windows 上 `git pull --ff-only mac:Desktop/projects/jun/core/codex-config main && git push origin main` → Mac `git fetch`。
- **Windows 重装**（在 `F:\core\codex-config`）：
  - `./scripts/pei_ai_univ_reinstall -global -root`（从 GitHub 安装，需先 push）
  - `~/mysoft/env/pyenv/pyforai/Scripts/python agy/install_agy.py`（这台机器的 `python3` 是 WindowsApps 占位程序）
  - 结果：改动的 3 个 skill 文件在 `~/.claude/skills`、`~/.agents/skills`、`~/.gemini/config/skills` 共 9 份副本与上游一致。`~/.claude/agents` 不存在（这台机器没装 agents），`p-reviewer` 未复制。

---

## 4. agy 自生成记忆修复（`847ba01`）

### 4.1 现状

- Windows 装有 deja 0.25.1，agy 插件 `deja` 已启用。插件常驻规则只在"用户纠正做法或定下不明显约束"时**不问用户直接** `remember`；2026-11-13 至 12-01 的 179 个 agy 会话只记下 10 条笔记。
- deja 笔记存于全局 `%APPDATA%\deja\notes.jsonl`，每条带 `project` 标签；`recall` 本项目优先，但同一项目存在两种写法（如 `ai_gemini` 与 `scratch/ai_gemini`）。笔记**不常驻上下文**，要靠模型调用 `recall` 且关键词命中，或 PreInvocation hook 首轮注入的最近会话摘要。
- agy 项目级定制路径（取自 agy 内置文档）：`GEMINI.md`、`AGENTS.md`、`.agents/rules/*.md`、`.agents/rules.json`、`.agents/skills/*/SKILL.md`。`trigger: model_decision` 的规则只常驻 `description`，正文由模型按需读取（progressive disclosure）；`always_on` 全文常驻。已有多个项目这样使用，如 `F:\scratch\sys_ssh_vscode\.agents\rules\zcm6-network-troubleshooting.md`。
- Windows `~/.gemini/GEMINI.md` 软链到 `codex/AGENTS_windows.md`，Claude、Codex 共读，不适合放 agy 专属的记忆规则。

### 4.2 决策（用户已确认）

改写 `agy/rules/agy-compaction-policy.md` 的"记忆分层与规则准入"，取代 11-28 的"默认进 deja"：

- **先问再写**，4 类触发：用户纠正做法或说明长期偏好（覆盖 deja 插件"直接记"）；多轮排查才找到的根因、环境坑或可行命令；代码和配置里看不出的项目决策、约束或截止时间；以后还会用到的外部资源位置。不提议：能现查的、只对本会话有用的、已记过的（先查 `.agents/rules/` 与 `deja recall`）。同一件事一个会话只问一次；用户说"记住"时直接写。
- **分流**：本项目的结论 → `<工作区根>/.agents/rules/<主题>.md`（`model_decision` + `description: 涉及……时读`，同主题追加）；跨项目或归属不清的 → `deja remember`。
- **三门槛**只管 `always_on` 规则、`agy/rules/` 与 `AGENTS*.md`。
- **作废旧记忆**补充 `.agents/rules` 的处理：直接改写或删掉那一条。

### 4.3 验证

- Windows 上 `agy -p` 经 ssh 运行会要求重新做 Google 登录，无法远程测试。改在 Mac agy 1.5.21（Windows 为 1.5.19）上用拷贝来的规则验证：
  - `model_decision` 规则平时只见 description，问到相关问题时自行读取正文，并答出只有正文里才有的命令 ✅
  - 新规则的 4 个场景题（项目内排查结论、跨项目纠正、用户说"记住"、同一会话重复出现）全部按规则作答 ✅
- `install_agy.py` 运行后，`C:\Users\louis\.gemini\config\rules\agy-compaction-policy.md` 与上游一致 ✅

---

## 5. 待办 / 待作者确认

1. ~~zcm6 未同步~~ **已完成**：zcm6 的 `~/mysoft/pei/codex-config` 快进到 `bc9c22c`，用 `~/mysoft/env/pyenv/codex/bin/python3` 运行 `install_agy.py`（同步 11 个文件、15 个 skill）和 `test_agy_tools.py`，均通过。系统自带的 `python3` 是 3.6，缺 `sys.stdout.reconfigure`，跑不了 `install_agy.py`。zcm6 上 `agy -p`（1.5.20）不调用工具即可复述新规则，确认已常驻加载。随后在 zcm6 运行 `pei_ai_univ_reinstall -global -root`，`~/.agents/skills`（实体）及软链到它的 `~/.claude`、`~/.openclaw`、`~/.hermes` 下的 skill 副本均与上游一致。
2. 在 Windows 新开 agy 会话真实触发一次，确认会先问、写入位置与格式正确（规则只对新会话生效）。
3. `~/.gemini/config/skills` 下 7 个 `openspec*` 在上游已删除，`install_agy.py` 提示手动清理。
4. deja 笔记的 `project` 写法不统一，影响"本项目优先"的召回。
5. Mac `jun/.claude/` 是手工改写的副本（rules、agents 与上游不是 1:1），上游再改时需人工同步。
6. ~~11-28 的 3 份 agy 交付文档未入库~~ **已完成**：`F:\scratch\ai_gemini` 不是 git 仓库，已将 `compaction-and-deja`、`session-hijack-forensics`、`ponytail-dual-install` 原样归档到本目录（`bc9c22c`）。
