# agy 上下文压缩防失忆与 deja-vu 双端部署交付报告

- **日期**：2026-11-28（America/Los_Angeles）
- **上游仓库**：`F:\core\codex-config`（Windows）/ `~/mysoft/pei/codex-config`（`zcm6`）
- **关联提交**：`2f80a95`、`a85e44e`、`fc5338d`、`7de9b6d`、`51f0cc2`（已推送至 `origin/main` 并同步至 `zcm6`）

---

## 1. 问题根因诊断（基于本机真实 `CHECKPOINT` 日志实证）

核查本机 CLI（`6d46e153...` `step_index: 405`）与桌面端 App（`6e385a3c...` `step_index: 335`）两次真实自动压缩的 `transcript_full.jsonl`，定位出 `agy` 原生压缩相比 Claude Code 易丢失约束与重犯被否决方案的 4 个根因：

1. **静态规则挤占动态约束**：`agy` 压缩步复用了完整前序缓存（`cache_read_tokens` 达 358K / 510K），可读取 `<user_rules>`；但未加引导时，摘要模型将 `AGENTS.md` 中的固定全局规则抄入 `## 7. Commitments & Constraints`，挤掉了本会话动态敲定的业务边界与路线结论。
2. **短回复脱离模型原方案**：`# User Requests` 虽保留了用户原话，但遇到“同意 / 按第二个来 / 那样不行”等简短回复时，上一轮模型的具体方案已被压掉，导致上下文断裂。
3. **只记命令报错、漏记设计否决**：`## 4. Errors & Fixes` 默认仅记录非零退出码等工具报错，未记录被用户口头否决的方案与排除原因，压缩后模型因默认先验反弹（Prior Reversion）重新回到被否决的老路。
4. **缺少压缩后文件重读与确定性快照回填**：Claude Code 在宿主代码层维护后台异步 `session-memory/summary.md`，并在压缩后自动重读最近修改的最多 5 个核心文件；`agy` 原生压缩后仅剩数千字摘要，无确定性文件/命令清单回填。

此外，二进制字符串扫描证实：`AGY_CLI_AUTO_COMPACT_OVERRIDE` 仅存在于 `agy.exe`（CLI），桌面端 `Antigravity.exe` 与 `language_server.exe` 不读取该环境变量。

---

## 2. 社区方案横评与选型结论（2026-11-28 GitHub API 实时数据）

| 仓库 | Stars | 类别 | 核心评估与取舍结论 |
| --- | ---: | --- | --- |
| `github/spec-kit` | 152,412 | Spec 工程框架 | 流程过重（大厂文档门禁），不适合日常交互排错，不采用 |
| `thedotmack/claude-mem` | 120,270 | 自动压缩记忆 | HN 普遍反映“垃圾抽屉效应”易二次污染上下文；需额外配 API Key；强依赖 Bun（不兼容 `zcm6` CentOS 7 glibc 2.17），淘汰 |
| `headroomlabs-ai/headroom` | 81,033 | 实时压缩代理 | 核心靠拦截 HTTP API 请求压缩负载，无法拦截 `agy` 闭源直连通道，不采用 |
| `Fission-AI/OpenSpec` | 75,913 | 增量 Spec 框架 | SDD 口碑最稳且官方支持 `--tools antigravity`，但必须手动触发 Skill 生成外部文件挂载，无法无感接管自由对话压缩 |
| `gsd-build/get-shit-done` | 64,111 | 反腐化编排 | 适合从零开发独立新项目，日常交互仪式感与 Token 开销偏重，不采用 |
| `volcengine/OpenViking` | 42,957 | 上下文数据库 | 原生支持 `--harness antigravity` 与分层目录，但需常驻后端并额外配置大模型/Embedding API Key，暂不采用 |
| `mksglu/context-mode` | 34,553 | 工具输出截流 | Antigravity 原生已内置 ~10 KB 命令截断落盘与 800 行/45 KB 读文件上限；社区适配版（152★）通过 `PreToolUse` 硬拦 >8 KB `read_file` 反而打断改代码且架空 `permissions.deny`，不安装 |
| `getzep/graphiti` | 33,155 | 时序知识图谱 | 强依赖 Neo4j/FalkorDB，部署过重，不采用 |
| `gastownhall/beads` | 29,177 | 图状任务库 | 偏跨会话任务依赖追踪，非压缩恢复层，暂不采用 |
| `Gentleman-Programming/engram` | 8,336 | 轻量 MCP 记忆 | 单 Go 二进制 + SQLite，但仅靠模型自觉调工具，无 `CHECKPOINT` 自动恢复包 |
| **`vshulcz/deja-vu`** | **1,686** | **全量日志索引 + 压缩自动恢复** | **最终选用**：单 Go 静态二进制、零 LLM/零 API 费用、0.7 ms BM25 检索；原生识别 Antigravity `CHECKPOINT` 在首轮 `PreInvocation` 自动回填 ≤4 KB 确定性恢复包，并跨 `agy`/Claude/Codex 共享本地历史 |

> **关于不在提示词中要求主模型前台写临时快照的决策**：`agy` 无后台异步旁路模型线程，若要求主模型每几轮前台调 `write_file` 维护快照，会拖慢每轮延迟并极易写成只增不删的臃肿文档。改由 `agy` 原生 `transcript.jsonl` + `deja` 的 ≤4 KB 恢复包在代码层零 Token 完成。

---

## 3. 已落地变更清单

### 3.1 环境变量与本机软件目录规范

| 项 | 位置 | 变更内容 |
| --- | --- | --- |
| Windows 用户环境变量 | 注册表 `HKCU\Environment` | 新增 `AGY_CLI_AUTO_COMPACT_OVERRIDE=350K`（PowerShell / CMD 直接调 `agy` 生效；Git Bash 内仍由 `~/.bash_soft_env` 的 `agy()` 包装函数设为 `320K` 扣 buffer 对齐 350K） |
| Windows 软件二级目录规范 | `F:\core\codex-config\codex\AGENTS_windows.md` (`a85e44e`) | 更新为按主题装入 `D:\software\<category>\<AppName>\`（现有分类：`ai`、`dev`、`net`、`office`、`sci`、`util`） |

### 3.2 `codex-config` 上游 `agy` 全局规则（双端 `always_on`）

1. **新增并迭代 `agy/rules/agy-compaction-policy.md`**（commits `2f80a95`、`fc5338d`、`7de9b6d`、`51f0cc2`）：
   - **生成 `<summary>` 的留弃准则**：丢弃冗长工具 I/O、完整日志、已完成试错（被否决路线仍记入 `## 4`）及已处理完的图片/截图/视频细节，当前未完任务先提炼关键视觉现象、定位与内容要点；严禁在 `## 7. Commitments & Constraints` 抄写 `<user_rules>` 静态规则；遇到用户简短确认/否定必须把当时模型对应的具体方案配对写出；在 `## 4. Errors & Fixes` 强制单列被用户否决或走不通的方案（标注 `DO NOT RETRY`）；在 `## 5. Active Context` 锚定精确路径与步骤。
   - **压缩后恢复首轮（`# Resuming from a compaction`）**：编辑前先用 `read_file` 重读 `Active Context` 中 3–5 个核心文件；细节模糊时按需检索 `CHECKPOINT` 附带的 `transcript.jsonl`。
   - **记忆分层与规则准入（`deja` vs `rules` vs `skills`）**：单次排障默认进 `deja`，仅满足跨会话重复踩坑/红线 + 无法现查 + 最小作用域三门槛才晋升静态规则；当用户推翻 `deja` 召回的旧结论时，除调 `remember` 记入新结论外，主动询问用户并代跑 `deja promote <session-id> --state rejected --note "<原因>"`（或 `deja forget --session <note-id>`）。
2. **更新 `agy/rules/agy-reply-style.md`**（commit `2f80a95`）：
   - 新增 **中途追加消息（Steer）不丢前问**：思考或工具调用中途收到追加消息时，默认视为补充约束/纠偏/追加子问题，将原问题与新补充一并完整作答。

### 3.3 `deja-vu v0.25.1` 双端部署与 `agy` 接入

| 平台 | 二进制与环境配置 | SHA256（核对官方 `checksums.txt`） | `agy` 挂载资产与索引规模 |
| --- | --- | --- | --- |
| Windows 本机 | `D:\software\ai\deja-vu\deja.exe`<br>`~/.bash_soft_env` 追加 `/d/software/ai/deja-vu` | `47abb294415fdb37447f45cbd146b83656cebe995e54011fedd0fd6f55b8b7bc`（通过） | `~/.gemini/config/plugins/deja/`（`PreInvocation` + `Stop` hooks、`rules/AGENTS.md`、`deja-history` skill）+ `~/.gemini/config/mcp_config.json`<br>已索引 **132 个会话（4,907 条消息，252 处可恢复编辑片段）** |
| `zcm6`（CentOS 7） | `~/mysoft/tools/deja-vu/0.25.1/deja`（软链 `current`）<br>`~/.bash_soft_env` 追加 `PATH`（位于 `SLURM_SHIM_BIN` 前） | `06fc206345fd11be884d78c9e0f87b080f8b64482131b6aac09e4d666f58acfc`（通过） | 同上结构写入 `zcm6:~/.gemini/config/`<br>已索引 **1,315 个会话（Claude 950 + Codex 370，共 33,787 条消息）** |

---

## 4. 实测验证记录

1. **双端配置同步与单测**：Windows 与 `zcm6` 分别执行 `agy/install_agy.py` 与 `agy/hooks/test_agy_tools.py`，`require_skill_agy`（6 项逻辑与真实 transcript 断言）、`statusLine` 契约与显式 skill 开关注入断言全部通过。
2. **真实 `CHECKPOINT` 压缩自动恢复实测**：截取本机真实 397 步自动压缩日志至 `CHECKPOINT` 行，输入 `deja.exe hook-antigravity`，毫秒级返回 `ephemeralMessage` 恢复包，完整带回本会话早期 `Standing instructions`、开局目标与压缩前最后请求、模型阶段结论、6 个修改文件精确路径及 6 条 `[passed]` 验证命令记录。
3. **跨会话检索与并行编辑预警实测**：`deja recall "AGY_CLI_AUTO_COMPACT_OVERRIDE"` 在 ~1 ms 内跨 5 个项目召回 8 个历史会话；本会话编辑 `AGENTS_windows.md` 前，`deja` 自动触发 `parallel edit radar` 提示 5 分钟前另一活跃会话 `557cb186-398` 的提交，验证实时生效。

---

## 5. 日常维护速查与备注

- **生效方式**：新开 `agy` CLI 会话或重启一次桌面端 Antigravity 2.0 即可完整加载更新后的全局规则与 `deja` 插件钩子。
- **手动升级 `deja-vu`**（默认不自动后台升级）：
  - Windows：`D:\software\ai\deja-vu\deja.exe update` 后按需执行 `deja install antigravity-auto --force`；
  - `zcm6`：下载新版至 `~/mysoft/tools/deja-vu/<ver>/` 切换 `current` 软链。
- **代码误改恢复**：若模型在未 `git commit` 前覆盖坏了某文件，可执行 `deja restore <文件路径>` 从本地会话日志恢复被替换前的片段。
- **备查说明**：前期沙盒测试 `OpenSpec` 时，`openspec init` 刷新了 `~/.agents/skills/openspec*` 下的 7 个副本目录（与本机 `~/.gemini/config/skills/openspec*` 原有副本一致，未安装全局 `openspec` npm 包）；如无需保留 `openspec*` 副本，后续可按需手动清理。

---

## 6. 后续修订（2026-11-28 晚：与 `agy-claude-studio` `/compact` 联动）

- **官方配置边界核实**：核对官方 `settings.json` v1 Schema（36 个字段）、App/Agent 设置文档及 `hooks.md`，确认官方不支持配置全局压缩预设词或 `PreCompact` 钩子；且 `/compact <文本>` 语义为 **Compact and continue**（压缩后会把文本当作新请求多触发一轮回复），仅裸 `/compact` 为 **Compact and stop**。
- **规则最小增量合入（`51f0cc2`）**：仅吸纳 `agy-claude-studio` 推荐 `clean` 预设中原有规则未覆盖的部分——显式去噪与未完任务多模态视觉要点提炼（避免与现有 4 条重复）——合入常驻 `agy/rules/agy-compaction-policy.md`，覆盖自动压缩、`agy` CLI 与桌面端裸 `/compact` 全链路；双端均已重跑 `install_agy.py` 与 `test_agy_tools.py` 通过。
- **本机插件配置对齐**：将 `C:\Users\louis\.gemini\antigravity\plugin_data\agy-claude-studio\config.json` 中 `compactPreset` 改为 `"empty"`，桌面端点击 `/compact` 后可直接回车“压完停住”，或在其后直接输入真正的下一步任务；设计缘由已记入 `deja`。
