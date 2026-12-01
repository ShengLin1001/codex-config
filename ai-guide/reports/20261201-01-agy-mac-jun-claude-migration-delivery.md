# 本地配置迁移至 Mac `~/Desktop/projects/jun`（Claude Code）交付报告

- **日期**：2026-12-01（America/Los_Angeles）
- **源环境**：本机 Windows 11（上游仓库 `F:\core\codex-config`，本地插件/配置 `C:\Users\louis\.gemini\config`）
- **目标环境**：`ssh mac`（宿主账号 `tixxin`，macOS arm64，Claude Code `2.1.333`，`/usr/bin/python3` 3.9.6）
- **目标根目录**：`/Users/tixxin/Desktop/projects/jun`（纯项目级部署，未改动 `tixxin` 的 `~/.claude/` 与 `~/.zshrc`）

---

## 1. 架构决策：为什么采用方案 A（二级子目录软链）

`~/Desktop/projects/jun` 本身只是非 git 根目录，实际工作会话在二级子目录（如 `core/graduate_thesis`、`temp/ai_claude`）启动。按 Claude Code 官方发现机制与 `2.1.333` 行为核对，若只在 `jun/` 根目录放配置，二级子目录启动时大部分配置会失效：

| 配置位置（若只放 `jun/`） | 在二级子目录启动 `claude` 是否生效 | 机制原因 |
| --- | --- | --- |
| `jun/CLAUDE.md` | 生效 | 启动时沿父目录向上遍历加载沿途所有 `CLAUDE.md` |
| `jun/.claude/rules/` | 不可靠 / 易失效 | 仅保证当前项目/git 根下加载 |
| `jun/.claude/skills/` 与 `.claude/agents/` | 遇独立 `.git` 即失效 | 向上查找遇到最近 git 仓库根即停止；`jun` 非 git 仓库，子项目建 git 后无法跨根读取 |
| `jun/.claude/settings.json` | 明确不生效 | 不做父目录向上遍历，只读启动目录当前 `./.claude/settings.json` |

**落地架构（方案 A）**：

- 唯一真源统一维护在 `jun/CLAUDE.md` 与 `jun/.claude/`；
- 每个二级（或任意层级）工作子目录通过 `jun/link-claude.sh` 挂载指向 `jun/.claude` 的相对软链（例如 `core/graduate_thesis/.claude -> ../../.claude`）；
- 若目标子目录为 git 仓库，`link-claude.sh` 自动将 `.claude` 写入其 `.git/info/exclude` 防止误提交；
- 终端 CLI、VS Code 插件与浮屿启动均原生生效，无需修改 `tixxin` 的 shell 配置，也不引入插件命名空间前缀。

---

## 2. 迁移清单与跨平台适配

### 2.1 主指令与规则（R1–R5）

| 编号 | 本地来源 | Mac 目标路径 | 适配与精简要点 |
| --- | --- | --- | --- |
| **R1** | `codex-config/codex/AGENTS_windows.md`（通用段） | `jun/CLAUDE.md` | 保留中文回复、防递归/批量删除红线、截图落盘、Skill 编写规范与交付文档命名；剔除 Win11/zcm6/浮屿/WordCraft/OVITO/pyforai 本机条目 |
| **R2** | `codex-config/agy/rules/user-preferences.md` | `jun/.claude/rules/user-preferences.md` | 去掉 agy 专属 `trigger:` frontmatter，正文完整保留 |
| **R3** | `codex-config/agy/rules/agy-reply-style.md` | `jun/.claude/rules/reply-style.md` | 去掉 agy `trigger:` 头及末尾 Windows WordCraft / `windows-mcp` 弹窗条款 |
| **R4** | `codex-config/agy/rules/agy-compaction-policy.md` | `jun/.claude/rules/compaction-policy.md` | 去掉 agy `trigger:` 头与依赖 `deja` 的记忆分层段；工具名 `read_file` 适配为 `Read`，静态规则路径适配为 `CLAUDE.md` / `.claude/rules/` |
| **R5** | `plugins/ponytail/.agents/rules/ponytail.md` | `jun/.claude/rules/ponytail.md` | Mac 未安装 ponytail 插件，直接将 `full` 模式规则正文内联写入（保留会话内显式切换/停用优先声明） |

### 2.2 Subagents（A1–A2）

| 编号 | 本地底本 | Mac 目标路径 | 适配要点 |
| --- | --- | --- | --- |
| **A1** | `codex-config/claude/agents/p-reviewer.md` | `jun/.claude/agents/p-reviewer.md` | `tools` 移除 `PowerShell`；skill 路径改为优先读 `.claude/skills/<name>/SKILL.md`（兼容 `~/.claude/skills/`）；移除未迁入的 `officecli` 引用 |
| **A2** | `codex-config/claude/agents/p-advisor-gaoyang.md` | `jun/.claude/agents/p-advisor-gaoyang.md` | 同上 |

### 2.3 Skills（S1 + S2，共 14 个）

来源均为 `F:\core\codex-config\skills-using\root\`，统一转为 UTF-8 + LF；其中 **8 个显式 skill** 由各 skill 的 `agents/openai.yaml`（`allow_implicit_invocation: false`）自动推导写入 `settings.json` 的 `skillOverrides`：

| 分组 | 自动触发（6 个） | 仅显式 `/<name>`（8 个，`user-invocable-only`） |
| --- | --- | --- |
| **S1 科研与论文** | `p-article-latex`、`p-plot-figure`、`p-humanizer` | `p-article-polishing`、`p-article-evaluated`、`p-research` |
| **S2 代码与协作** | `p-code-style`、`p-git-commit`、`p-agent-doc-writing` | `p-code-review`、`p-diagnosing-bugs`、`p-tdd`、`p-grill-me`、`p-handoff` |

> 说明：`p-article-polishing/ref/` 下 5 份约 16 MB 的语料归档原文 PDF 未同步（`references/corpus.md` 明确标注日常润色不读原 PDF，全部提炼表达均在已同步的 `references/language.md`、`structure.md`、`corpus.md` 中）。

### 2.4 Hooks 与项目级 `.claude/settings.json`（H1–H3）

- **`jun/.claude/hooks/require_skill.py`**（H1）：基于 `codex-config/claude/hooks/require_skill.py`，在 `get_installed_skill()` 中补充 `Path(__file__).resolve().parents[1] / "skills"`，确保任意子目录运行都能定位到 `jun/.claude/skills`。
- **`jun/.claude/hooks/gate.json`**（H1）：按已迁入的自动 skill 裁剪，移除未安装的 `officecli` 及 Windows/Android MCP `tool_gates`，保留：
  - `gates`：`p-code-style`（`.py/.sh/.bash/.slurm/.sbatch`）、`p-plot-figure`（`*plot*.py`/`*fig*.py`/`plot/**/*.py`）、`p-agent-doc-writing`（`SKILL.md`/`AGENTS.md`/`CLAUDE.md`/`.claude/rules/*.md`）、`p-article-latex`（`.tex`）
  - `command_gates`：`p-git-commit`（`*git commit*`）、`p-article-latex`（`*xelatex*`/`*pdflatex*`/`*lualatex*`/`*latexmk*`）
- **`jun/.claude/settings.json`**（H1 + H2 + H3）：
  - `hooks.PreToolUse`：matcher `Write|Edit|NotebookEdit|Bash`，调用 `"/usr/bin/python3" "/Users/tixxin/Desktop/projects/jun/.claude/hooks/require_skill.py"`（timeout 10s）
  - `skillOverrides`：上述 8 个显式 skill 设为 `"user-invocable-only"`
  - `permissions.deny`：`Bash(rm -rf *)`、`Bash(rm -fr *)`、`Bash(rm -r *)`、`Bash(rm -R *)`、`Bash(rm --recursive *)`

### 2.5 软链脚本与已挂载目录

- **脚本**：`jun/link-claude.sh`（`-rwxr-xr-x`，支持 `-dry_run`、任意层级相对路径计算、幂等检查、拒绝覆盖已有真实 `.claude` 目录、自动维护 `.git/info/exclude`）
- **已挂载子目录**：
  - `/Users/tixxin/Desktop/projects/jun/core/graduate_thesis/.claude -> ../../.claude`
  - `/Users/tixxin/Desktop/projects/jun/temp/ai_claude/.claude -> ../../.claude`

### 2.6 按确认未迁移的项

- **规则**：R6（`academic-and-forum-rules`）、R7（`independent-session`）、R8（`windows-env-and-tools`、`zcm6-hpc-and-vasp-pitfalls`）
- **Skills**：S3 全部（Windows/设备专属、缺本机 `officecli`/`soffice` 依赖的 PPT/图表 skill、`openspec` 系列 7 个、特定仓库 project skills 6 个）与 P1（`scientific-literature` 插件抽取项）
- **Hooks / Plugins / MCP**：Windows 本机状态 hooks（`fuyu`、`agy-quota-hub`、`claude-sessions`）、agy 专属插件、`deja`（Mac 未装）、本机 MCP（`playwright`/`windows-mcp`/`mobile-mcp`）

---

## 3. 核验记录

| 核验项 | 执行命令 / 范围 | 结果 |
| --- | --- | --- |
| 打包前静态检查 | JSON 解析、`py_compile`、UTF-8 + LF 检查、无残留 `trigger:` / `PowerShell` / `deja` / `read_file` / `WordCraft` / `windows-mcp` | ✅ 全部通过 |
| 软链脚本语法与幂等 | `bash -n link-claude.sh` → `-dry_run` → 首次挂载 → 二次重复挂载 | ✅ 全部通过（2 个子目录成功挂载并幂等识别） |
| 门禁脚本 Mac 实测 | macOS `/usr/bin/python3` 运行 11 项用例（首次写 `.py` 拦 / 同会话二次放行 / 已加载放行 / 绘图双门 / `.tex` / `CLAUDE.md` / `git commit` / 只读 `grep` 不误拦 / `.txt` 与已裁剪 `.pptx` 放行 / `cwd=/tmp` 仍命中 `parents[1]/skills`） | ✅ 11/11 通过 |
| Claude Code 配置校验 | 在 `jun/core/graduate_thesis` 下执行 `claude doctor` | ✅ `settings.json` 无格式或字段报错（仅 1 条无头 SSH 常见 Keychain 未解锁告警） |

---

## 4. 日常使用与后续维护速查

1. **新开子项目挂配置**（支持二级或任意深层子目录）：
   ```bash
   ~/Desktop/projects/jun/link-claude.sh core/new_project
   # 预览不写入：
   ~/Desktop/projects/jun/link-claude.sh -dry_run core/new_project
   ```
   若子项目本身已有独立的真实 `.claude/` 目录，脚本会拒绝覆盖，此时按需只软链其内部的 `skills` / `agents` / `rules` / `hooks` / `settings.json` 即可。
2. **首次交互式抽查建议**：在 Mac 本机打开 `~/Desktop/projects/jun/core/graduate_thesis` 启动 `claude` 后，运行一次 `/doctor` 和 `/agents`，确认与宿主账号 `tixxin` 全局 `~/.claude/CLAUDE.md` 无规则冲突，且 `p-reviewer` / `p-advisor-gaoyang` 与 14 个 skills 均正常列出。
3. **跨机维护方向**：通用 rules、agents、skills 的单一真源仍在 Windows `F:\core\codex-config`，后续在 Mac 使用中如修订通用规范，记得回写到上游仓库保持一致。
4. **已知环境限制**：
   - Mac 当前无 `xelatex` / `pdflatex` / `latexmk`，`p-article-latex` 可用于 `.tex` 编辑与排版，本地编译需另装 MacTeX / TeX Live 或送远端编译。
   - 如后续需要在 Mac 扩充 `p-article-polishing` 语料库，再单独同步 Windows 侧 `p-article-polishing/ref/*.pdf`（5 份，约 16 MB）。
