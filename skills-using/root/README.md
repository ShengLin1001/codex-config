# skills-using/root 调用方式汇总

本目录未用 `explicit/` `implicit/` 目录分组。隐式类靠 `description` 触发条款路由；显式类另有硬开关，见下。

## 显式调用（用户点名 / 明确要求才触发）

硬开关只有一处：`agents/openai.yaml` 的 `policy.allow_implicit_invocation: false`。Codex 直接认它（用 `$<name>` 调用）；Claude Code 靠 `pei_ai_univ_reinstall -hook` 把它翻译成 settings.json 的 `skillOverrides: user-invocable-only`（只能由用户输入 `/<name>` 调用，自然语言点名不会加载）。不在 SKILL.md 加 `disable-model-invocation`。`description` 里的 `Use ONLY when` 只是软约束。

| Skill | 触发判据 |
|---|---|
| p-literature-download | `Use ONLY when the user explicitly asks`；正文要求显式点名，如 `$p-literature-download` |
| p-tdd | `Use ONLY when the user explicitly asks for test-driven`；事后补测试不触发 |
| p-code-review | `Use ONLY when ... explicitly asks`；裸「review」/ 贴 diff 不自动启动，需 `$p-code-review` |
| p-grill-me | `Use ONLY when ... explicitly asks`；任务中的普通澄清提问不触发 |
| p-diagnosing-bugs | `Use ONLY when ... explicitly asks`；语法错 / 一行小修 / 已知原因不触发 |
| p-handoff | `Use ONLY when ... explicitly asks`；普通「总结刚才做了什么」不触发 |
| p-research | `Use ONLY when ... explicitly asks`；已在上下文的事实 / 快速查阅不触发 |
| p-article-evaluated | `Use ONLY when ... explicitly asks`；只诊断不改写，需 `$p-article-evaluated` |
| p-article-polishing | `Use ONLY when ... explicitly asks`；改写 / 润色 / 定 outline，需 `$p-article-polishing` |
| p-ppt-academic | `Use ONLY when ... explicitly asks`；仅 Windows，碰到 .pptx 不自动启动，需 `$p-ppt-academic` |
| p-research-diagram | `Use ONLY when ... explicitly asks`；仅 Windows，画技术路线图 / 研究框架图，需 `$p-research-diagram` |
| p-pdf-annotate | `Use ONLY when ... explicitly asks`；仅 Windows，给文献 PDF 加高亮批注、生词与语法注释、图解读和首页总结便签，需 `$p-pdf-annotate` |

## 隐式调用（按任务类型 / 动作自动触发）

| Skill | 触发时机 |
|---|---|
| p-agent-doc-writing | 写 / 重构 agent 指令文件前（`ALWAYS invoke BEFORE`） |
| p-code-style | 写 / 改 PJ 脚本类代码前，含一行小修（`ALWAYS invoke BEFORE`） |
| p-git-commit | 写 commit message 前（`ALWAYS invoke BEFORE`） |
| p-humanizer | 交付对外文字（帖子、文章、宣传文案、公告、自荐）前，或用户要求「去 AI 味」时（`ALWAYS invoke BEFORE`）；不管代码、commit、调研笔记 |
| p-edge-browser | 用 Playwright MCP 浏览器前，或 WebFetch 失败 / 需登录态、点击、填表、下载时（`ALWAYS invoke BEFORE`） |
| p-windows-desktop | 第一次调用 windows-mcp 操作桌面前（`ALWAYS invoke BEFORE`）；仅 Windows |
| p-plot-figure | 写 / 改 matplotlib 绘图代码前（`ALWAYS invoke BEFORE`） |
| p-article-latex | 写 / 转换 / 改期刊稿件 LaTeX 前，含小改版式、去色、重编译（`ALWAYS invoke BEFORE`） |
| p-md2word | 将 Markdown 审稿回复或学术文稿转为 Word（`.docx`）或调 Word 排版/原生上下标前（`ALWAYS invoke BEFORE`）；跨平台通用 |
| p-response-letter | 撰写、重写或润色期刊审稿回复信（Response Letter / Rebuttal）前（`ALWAYS invoke BEFORE`）；跨平台通用 |
| p-android-phone | 用 adb、mobile-mcp 或 Mika 操作备用安卓机前（`ALWAYS invoke BEFORE`）；仅 Windows |
| p-hpc-workflow | 在任意远程集群（`zcm6`/`nc-n40`/`BSCC-A8`/`nc-e`/`dghpc` 等）规划、提交、监控或后处理 Slurm/VASP/LAMMPS/n2p2/GPU 作业前（`ALWAYS invoke BEFORE`）；双端通用，配 `gate.json` 门禁 |
| officecli | 读 / 改 / 新建 .docx/.xlsx/.pptx；仅 Windows，格式细则由 `officecli load_skill pptx\|word\|excel` 按需输出 |

## 备注

- 显式类 skill 均在 `SKILL.md` 正文加了 `## 触发条件` 段，写明 `/<name>`（Claude Code）与 `$<name>`（Codex）两种调用方式。
- 被 `~/.claude/hooks/gate.json` 强制要求加载的 skill 不能设成显式，否则模型无法加载，流程会卡死。
- p-code-review 与内置 `code-review` skill 触发词曾重叠，改为显式点名后，裸「review」交给内置。

## 外部来源的 skill

`p-literature-download`、`p-edge-browser`、`p-ppt-academic` 源自各自的 GitHub 仓库，
已断开 subtree 同步，只在本仓库维护，规则见仓库根 `AGENTS.md`。

`p-humanizer` 改写自 op7418/Humanizer-zh 和 blader/humanizer（均 MIT），同目录 `LICENSE` 保留两份版权声明，不跟上游同步。

`officecli` 的 `SKILL.md` 原样拷自 officecli 二进制生成的版本，`agents/openai.yaml` 是本仓库加的。
officecli 升级时会自动刷新已装的 `~/.agents/skills/officecli/SKILL.md`，本仓库这份只在重装时用，落后了就拷回来：

```bash
cp ~/.agents/skills/officecli/SKILL.md skills-using/root/officecli/SKILL.md
```
