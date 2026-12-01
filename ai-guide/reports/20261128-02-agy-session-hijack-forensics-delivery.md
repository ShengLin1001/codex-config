# Antigravity 会话劫持与决策覆写取证、Issue 提报及双端止血交付报告

- **日期**：2026-11-28（America/Los_Angeles）
- **关联会话**：[`6e385a3c`](conversation://6e385a3c-291c-4b87-97f9-cb54ae68d8b9)（事故会话）、[`bc6cd1d5`](conversation://bc6cd1d5-4c12-48e5-ae03-d7d5733d2cfd)（前期压缩治理）、[`d9de80c2`](conversation://d9de80c2-f72d-4390-b64e-4de25682359d)（本次取证与处置）
- **关联前期报告**：[20261128-01-agy-compaction-and-deja-delivery.md](file:///F:/scratch/ai_gemini/ai-guide/reports/20261128-01-agy-compaction-and-deja-delivery.md)
- **已提报官方 Issue**：[google-antigravity/antigravity-cli#1994](https://github.com/google-antigravity/antigravity-cli/issues/1994)（关联 `#1884`、`#1935`、`#1872`、`#1818`）

---

## 1. 核心结论

针对 `agy-quota-hub` 会话 `6e385a3c` 中「未遵守前序已确认决定、反向部署 VPS 5 分钟 cron」的异常，经逐行核对原始 `transcript.jsonl` / `transcript_full.jsonl`、Prompt Token 缓存指纹、Windows 进程命令行及 `~/.gemini/antigravity/log/cli-*.log`，得出明确根因定性：

1. **违背决定既非自动压缩所致，也非模型自行走偏**：事故发生在自动压缩前 **2.5 小时**，且模型在收到用户确认后已按正确方向开始执行。
2. **真正主因是跨客户端「会话劫持」（Antigravity 运行时并发锁 Bug）**：本机 VS Code 安装的 `google.google-antigravity@1.13.0` 扩展在打开任意 VS Code 窗口后 **1 秒内**自动拉起独立进程 `agy.exe --hub --app_data_dir=antigravity`（CLI `1.5.18` / 内置 LS `2.35.2`），与正在运行的 Antigravity Desktop App 2.0（`2.36.0.0`）共用同一数据目录 `~/.gemini/antigravity`。该进程 3–5 秒后执行 `server.go:5331] Resuming N conversation(s) interrupted by server restart`，**未校验原服务端是否存活**便强行接管活会话并发执行，原地按 `step_index` 覆写了包含用户拍板的 **3 条已提交 `USER_INPUT`**，进而照旧计划完成部署。
3. **自动压缩背的是第二口锅**：21:08 用户发起追问后 1 分钟触发 `CHECKPOINT`（21:09:38），摘要只保留后续工程清单、漏摘用户质疑，导致 21:20 汇报时漏答。

---

## 2. 原始日志取证与时间线（洛杉矶时间 PST）

### 2.1 `6e385a3c` 关键事件链（2026-11-27）

| 时间（PST） | 事件来源 / 日志锚点 | 事实经过 |
| --- | --- | --- |
| `18:13:41` | [cli-20261127_181341.log](file:///C:/Users/louis/.gemini/antigravity/log/cli-20261127_181341.log) (`PID 28016`) | VS Code 扩展拉起 `agy.exe --hub`（LS `2.35.2`）；`18:13:43.970` 触发 `server.go:5331] Resuming 2 conversation(s)`，向 `6e385a3c`（`L166`）与子代理注入伪「server restart」通知，随后出现 `step=165–178` 重复及重复派发 `p-reviewer`（`L183`）。 |
| `18:29:16–17` | `Win32_Process` & [cli-20261127_182917.log](file:///C:/Users/louis/.gemini/antigravity/log/cli-20261127_182917.log) (`PID 16416`) | 打开 VS Code 窗口后 1 秒，扩展拉起 `agy.exe --hub --hub-port=56875 --app_data_dir=antigravity --add-dir=f:\scratch`。 |
| `18:29:21` | `cli-20261127_182917.log` & `L202` | `server.go:5331] Resuming 4 conversation(s) interrupted by server restart`——同时劫持主会话 `6e385a3c` 及 3 个活跃子代理（`afdf725f`、`b8202628`、`ce19fae0`）。`18:30:06`（`L215`）与 `18:30:13`（`L216`）连发两条几乎相同回复。 |
| `18:34:02–18:39:01` | App 主循环分支 A（`L228`–`L249`） | 用户提出 `agy -p` 风控担忧（`step=204`）、追问过点自动清零（`step=209`）并回复「确认」（`step=216`）；模型立即按最稳妥方案启动执行（`step=217`：读 `server/db.py`、跑 `pytest`、SSH 列出 `/root/.gemini` 准备清凭证，`18:39:34` 完成）。 |
| `18:35:20–18:39:34` | VS Code 劫持分支 B（`L232`–`L270`） | 停留在旧状态（`cache_read_tokens=374,102`，不含 `L228`/`L237`/`L247`）的劫持副本被子代理完工/报错回调唤醒。`18:38:50` 采集器子代理 `ce19fae0` 在 `PID 16416` 侧抛出 `expected pending tool step at index 82, got status CORTEX_STEP_STATUS_DONE` 中断；分支 B 从 `step=198` 递增写回，直接覆盖分支 A 槽位 `step=204–221`。 |
| `18:43–18:53` | `L323–L381` | 接管会话的分支 B 按 18:00 旧计划在 `vultr-lax` 部署 5 分钟 `-poll_agy` cron；全程总 prompt 从 ~379k 单调增至 ~493k，**未触发任何压缩**。 |
| `21:00–21:08` | `L382–L387` | 用户两次质问为何装了 cron；因状态数组内已无 `L228`–`L249`，模型在 `L386` 给出错误解释。 |
| `21:09:38` | `L397` (`step=335`, `CHECKPOINT`) | 全会话**唯一一次自动压缩**触发（`cache_read_tokens=510,713`）；摘要遗漏用户质疑，引发 `21:20`（`L484`）漏答。 |

### 2.2 决定性技术铁证

1. **`step_index` 原地覆写对照（`6e385a3c` 全会话共 61 处重复）**：
   - `step=204`：`L228`（`18:34:02` `USER_INPUT` 风控质疑）→ 被 `L246`（`18:38:58` `GENERIC` 工具输出）覆写；
   - `step=209`：`L237`（`18:38:00` `USER_INPUT` 清零追问）→ 被 `L255`（`18:39:20` `GENERIC` 读 `README.md`）覆写；
   - `step=216`：`L247`（`18:39:01` `USER_INPUT`「确认」）→ 被 `L263`（`18:39:30` `GENERIC` 读 `setup_client.py`）覆写；
   - `step=217`：`L249`（`18:39:01` 模型确认执行最稳妥方案）→ 被 `L264`（`18:39:31` `GENERIC`）覆写。
2. **逐 Token 缓存指纹证明**：分支 A 刚在 `18:39:34` 查完 `/root/.gemini`，紧接着触发的 `L270`（`step=222`）收到的 Prompt 大小（`input_tokens=9,615, cache_read_tokens=390,961`）与 3 秒前分支 B 的 `L267`（`step=219`：`input_tokens=9,615, cache_read_tokens=390,961`）**精确到单个 token 完全一致**，证明记忆已彻底切回旧分支。
3. **宿主机械清单证明**：21:09 压缩时由 Antigravity 运行时直接从活状态数组提取的 `# User Requests` 列表中，第 5 条为 `L218`（「登陆了」），第 6 条直接跳至 `L382`（「你不是说不在vps上部署轮询吗？」）——`L228`/`L237`/`L247` 已从内存与持久化轨迹数组中蒸发，仅留存于只追加的 `transcript.jsonl`。

---

## 3. 本机全量扫描：触发条件与副作用

### 3.1 142 份本地历史会话实证统计

扫描 `~/.gemini/antigravity/brain`（App 37 份）与 `~/.gemini/antigravity-cli/brain`（CLI 105 份）：

| 会话 | 子代理 | 后台任务 | 触发时间（PST） | 劫持日志（`server.go:5331`） | 重复 `step_index` | 覆写 `USER_INPUT` |
| --- | :---: | :---: | --- | --- | ---: | ---: |
| `6e385a3c`（主会话） | 是 | 是 | 11-27 18:13 / 18:29 | `Resuming 2` / `Resuming 4` | 61 | 3 |
| `ce19fae0`（子代理） | 否 | 是 | 11-27 18:13 / 18:29 | 同上 | 41（step 82 崩溃） | 0 |
| `b8202628`（子代理） | 否 | 否 | 11-27 18:29 | 同上 | 37 | 0 |
| `afdf725f`（子代理） | 否 | 否 | 11-27 18:29 | 同上 | 18 | 0 |
| `182ae4cf`（单会话） | **否** | 是 | **11-28 06:37** | `Resuming 1`（[cli-20261128_063745.log](file:///C:/Users/louis/.gemini/antigravity/log/cli-20261128_063745.log)） | 2 | 0 |
| `agy` CLI 105 份会话 | 混合 | 混合 | — | 0 次（目录独立） | 0 | 0 |

### 3.2 关键规律与副作用

- **不依赖用户操作插件**：仅打开任意 VS Code 窗口，扩展 1 秒内自动在后台拉起 `agy.exe --hub`，4 秒内即无差别扫描并劫持 `~/.gemini/antigravity` 下所有 `in-progress` 会话。
- **不限于多 subagent，但多 subagent 放大危害**：单 agent 同样会中招（如 `182ae4cf`，0 subagent，开 VS Code 当场撞出 `step=95/96` 冲突）；而多 subagent 一方面把 `in-progress` 命中窗口从数秒拉长到十几分钟，另一方面子代理异步回调会不断唤醒劫持副本继续往前推进 `step_index`，把 1–2 步轻微错乱放大为静默抹掉多轮用户决策。
- **已知 5 类副作用**：静默覆写 `USER_INPUT` 与决策、执行被否决旧方案或并发改文件报 `target content not found`、触发 `expected pending tool step at index N` 崩溃、重复推理/子代理白烧额度（社区 `#1884` 出现过 4 分钟烧 \$344 递归分叉）、跨会话 MCP server 串台（`#1872`）。

---

## 4. 已完成处置与验收结果

### 4.1 向官方提报脱敏 Bug Issue
- **Issue**：[google-antigravity/antigravity-cli#1994](https://github.com/google-antigravity/antigravity-cli/issues/1994)
- **标题**：`[Bug]: VS Code extension's agy --hub (--app_data_dir=antigravity) hijacks live Antigravity App conversations via server.go:5331, silently overwriting committed USER_INPUT steps`
- **脱敏验收**：发布前经正则扫描确认 `0` 条个人用户名、项目名、域名、主机名、成员名、真实 UUID 或令牌泄露。

### 4.2 本机与 `zcm6` 卸载 VS Code 反重力扩展

| 端侧 | 执行命令 | 验收结果 |
| --- | --- | --- |
| Windows 本机 VS Code | `D:\software\dev\VSCode\bin\code.cmd --uninstall-extension google.google-antigravity` | `google.google-antigravity@1.13.0` 卸载成功，`--list-extensions` 已清空 |
| `zcm6` VS Code Server | `~/.vscode-server/bin/661626d0.../bin/code-server --uninstall-extension google.google-antigravity` | `google.google-antigravity@1.13.0` 卸载成功，`--list-extensions` 已清空，无运行中 `agy --hub` 进程 |

- **待用户收尾动作**：重启本机已打开的 VS Code（或执行 `Reload Window`），使旧扩展宿主残留的 2 个后台进程 `agy.exe --hub`（PID `16416`、`18240`）干净退出。Antigravity Desktop App 2.0 与终端 `agy` CLI 均不受卸载影响。

---

## 5. App / CLI 并发安全边界与避坑速查

实测环境变量与日志确认：**Antigravity App 2.0** 使用 `~/.gemini/antigravity`，**外部终端 `agy` CLI** 使用 `~/.gemini/antigravity-cli`，二者会话目录物理隔离。在官方修好 `#1884` / `#1935` / `#1994` 之前，按以下边界使用：

| 并发组合 | 会触发 `server.go:5331` 会话劫持？ | 使用建议 |
| --- | :---: | --- |
| **App 2.0 内同时开多个会话标签页** | 不会 | 同进程 `language_server.exe` 调度，最安全 |
| **App 2.0 + 外部终端 1 个 `agy` CLI** | 不会 | 会话目录隔离；同项目并发改代码时改用 `git worktree` 或一读一写避免文件/Git 冲突 |
| **外部终端同时开 2+ 个 `agy` CLI** | **会（高危）** | 共用 `~/.gemini/antigravity-cli`，避免并发多开 |
| **App 2.0 内套娃运行 `agy` CLI** | **有风险** | App 子 shell 继承 `ANTIGRAVITY_APP_DATA_DIR=~/.gemini/antigravity`，禁止套娃调用 |
| **App 2.0 + VS Code 反重力扩展** | **会（高危）** | 共用 `~/.gemini/antigravity`，双端已卸载切断 |

> **配合 `20261128-01` 报告的补强建议**：`agy-compaction-policy.md` 与 `deja-vu` 解决压缩失忆与漏答；卸载 VS Code 扩展 + 避免并发多开 CLI 解决 `server.go:5331` 劫持覆写。遇到关键架构/安全拍板（尤其是推翻旧方案时），顺手让模型先写入 `AGENTS.md` 或计划文件落盘，可彻底隔离内存轨迹异常风险。
