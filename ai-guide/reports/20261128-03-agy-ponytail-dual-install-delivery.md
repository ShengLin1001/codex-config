# agy 双端官方安装 Ponytail 与常驻引用规则交付报告

- **日期**：2026-11-28（America/Los_Angeles）
- **适用环境**：本机 Windows 11（`agy 1.5.19`）+ 远端 HPC `zcm6`（CentOS 7 / glibc 2.17，`agy 1.5.20` `linux-x64-musl`）
- **上游仓库**：`F:\core\codex-config`（Windows）/ `~/mysoft/pei/codex-config`（`zcm6`）
- **关联提交**：`3e9da74`（`chore(agy): :wrench: 添加双端引用式 ponytail 常驻规则`，已推送至 `origin/main` 并快进同步至 `zcm6`）

---

## 1. 缺失根因排查

本机换新电脑（Win10 → Win11）后 `agy` 中 `ponytail` 丢失，由两处断层叠加导致：

1. **未纳入 `codex-config` 上游真源**：旧机 `agy` 里的 `ponytail` 包含 `~/.gemini/config/plugins/ponytail/`（5.3.3，最初自 Claude Code 导入）与手工复制的 `~/.gemini/config/rules/ponytail.md`（当时顺手 `scp` 了一份到 `zcm6`）；两者均未放进 `codex-config/agy/`，`install_agy.py` 不会重建。
2. **新机迁移脚本未搬运 `plugins/` 与 `rules/`**：`F:\inbox\kit\import_from_t7.ps1` 仅迁移了 `mcp_config.json`、`settings.json`、`conversations` 与 `brain`；后续 `setup_new_pc_ai_toolchain.ps1` 仅运行了 `install_agy.py`，未重装 `ponytail` 插件。

---

## 2. 双端官方插件安装与 `zcm6` 排障

### 2.1 官方安装命令

依据 `DietrichGebert/ponytail` 官方 `INSTALL.md`（`## Antigravity CLI`），双端统一执行官方安装命令：

```bash
agy plugin install https://github.com/DietrichGebert/ponytail
```

| 端 | `agy` 版本 | 插件版本与来源 | 已加载组件 | 安装路径 |
| --- | --- | --- | --- | --- |
| **Windows 本机** | `1.5.19` | `ponytail (enabled, 5.3.3)`，`antigravity` | `6 skills`（`ponytail`、`ponytail-audit`、`ponytail-debt`、`ponytail-gain`、`ponytail-help`、`ponytail-review`） | `C:\Users\louis\.gemini\config\plugins\ponytail` |
| **`zcm6`** | `1.5.20` | `ponytail (enabled, 5.3.3)`，`antigravity` | 同上 `6 skills` | `/public3/home/scg6928/.gemini/config/plugins/ponytail` |

### 2.2 过程中处理的两处异常

- **Windows 首次安装重命名被拒**：首次执行在 `rename .install-*/plugin -> plugins/ponytail` 阶段报 `Access is denied`（Windows 文件监控/杀软短时占用目录句柄）；确认目录权限正常且无残留临时目录后重试一次成功。
- **`zcm6` 内置自动更新覆写 `musl` 二进制**：检查时发现 `~/mysoft/tools/agy/1.5.16/agy` 于 11 月 27 日被内置 auto-updater 原地覆写成 glibc 动态版，执行报 `GLIBC_2.18 / 2.25 / 2.26 not found`。已执行 `~/mysoft/tools/agy/upgrade_agy.sh` 拉取并通过 SHA512 校验恢复至官方 `1.5.20` `linux-x64-musl` 静态包（`current -> 1.5.20`，旧 `1.5.16` 目录保留未删），并将该实测踩坑记入 `deja`（项目 `ai_gemini`）。

---

## 3. 常驻 `full` 规则方案（对齐 Claude Code）

### 3.1 `agy` 与 Claude Code 机制差异

- **Claude Code**：依赖插件的 3 个 Node.js 生命周期 hook（`SessionStart` / `UserPromptSubmit` / `SubagentStart`）自动注入 `full`，并在执行 `/ponytail lite|full|ultra|off` 时改写状态文件动态替换。
- **Antigravity CLI (`agy`)**：官方插件**不接生命周期 hook**，且 `agy` 不自动加载插件内的 `.agents/rules/ponytail.md`，仅靠官方插件无法保证每轮常驻 `full`。

### 3.2 落地实现（零复制引用式规则）

在 `codex-config` 按平台目录新增极简 `always_on` 规则包装，通过 `agy` 原生 `@[ponytail](<绝对路径>)` 直接内联官方插件内置规则正文（插件升级自动跟随，无需手工拷贝正文），并附带会话内 `/ponytail` 显式切换优先条款：

| 上游文件（`codex-config`） | 同步目标 | 引用目标（官方插件内置） |
| --- | --- | --- |
| `agy/rules/windows/ponytail.md` | `C:\Users\louis\.gemini\config\rules\ponytail.md` | `C:/Users/louis/.gemini/config/plugins/ponytail/.agents/rules/ponytail.md` |
| `agy/rules/zcm6/ponytail.md` | `/public3/home/scg6928/.gemini/config/rules/ponytail.md`（覆盖原 11 月 22 日手工副本） | `/public3/home/scg6928/.gemini/config/plugins/ponytail/.agents/rules/ponytail.md` |

### 3.3 已知边界

- `full` → `ultra`（加严）在会话内切换顺畅；
- `full` → `lite` / `off`（放宽或关闭）无法在文件层关闭 `<user_rules>` 静态常驻规则，属于会话内软覆盖，遇到 `/compact` 后可能回弹为 `full`（本次未对跨 `/compact` 切换做专项实测）。

---

## 4. 双端核验记录

| 核验项 | Windows 本机（`1.5.19`） | `zcm6`（`1.5.20`） |
| --- | --- | --- |
| `agy plugin list` | ✅ `ponytail (enabled, 5.3.3)`，`6 skills` | ✅ `ponytail (enabled, 5.3.3)`，`6 skills` |
| `install_agy.py` 同步 | ✅ 同步 11 文件 / 23 skills（显式 13） | ✅ 同步 11 文件 / 15 skills（显式 8） |
| `test_agy_tools.py` 单测 | ✅ 全部断言通过 | ✅ 全部断言通过 |
| 新进程 `agy -p` 实测内联展开 | ✅ 不调工具即逐字读出 `# Ponytail, lazy senior dev mode` 与 `Never cut:` 全文 | ✅ 不调工具即逐字读出 `# Ponytail, lazy senior dev mode` 与 `Never cut:` 全文 |

---

## 5. 日常维护速查

- **生效时机**：新开会话或重启 `agy` 后，常驻 `full` 规则与 6 个 `/ponytail*` skills 全部生效。
- **插件更新**：更新官方 `ponytail` 插件后，规则正文随插件 `.agents/rules/ponytail.md` 自动生效，无需改 `codex-config`。
- **彻底卸载注意**：若日后卸载 `ponytail` 插件，须同步移除 `codex-config/agy/rules/{windows,zcm6}/ponytail.md` 及双端 `~/.gemini/config/rules/ponytail.md`，避免悬空路径引用。
- **`zcm6` 自动更新兜底**：若 `zcm6` 再次因内置更新覆写导致 `GLIBC_* not found`，执行 `~/mysoft/tools/agy/upgrade_agy.sh`（同版本被覆写时加 `-force`）即可恢复官方 `musl` 静态包。
