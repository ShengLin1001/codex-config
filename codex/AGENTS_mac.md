# 全局约束

## 回复语言

回复用户用中文；代码、命令、路径和专有名词保持原文。

## 文件删除安全

不要批量删除文件或目录。严禁 `rm -rf`、`rmdir /s`、`rd /s`、`del /s`、`Remove-Item -Recurse`。删除时每次只删一个明确指定的文件路径。批量清理需用户手动操作。

## 平台环境

macOS（Apple Silicon，zsh）。非交互 SSH 依赖 `~/.zshenv` 注入 `/opt/homebrew/bin` 与 `~/.local/bin`；调用 Homebrew 或 `uv`/`agy`/`codex` 工具若找不到命令，先查 `PATH` 或写全路径。

宿舍网络由上级路由器 `RAX3000Me`（OpenClash Redir-Host 透明代理，默认 `Final=DIRECT`）统一分流，本机日常不开 Clash Verge Rev；网络排障保留 `100.64.0.0/10`（Tailscale）与校园网直连。

宿舍路由器运维优先走免密 `ssh router`（有线 `192.168.88.1`，Tailscale 备用 `ssh router-ts` `100.75.114.64`）：只读巡检温度/流量/日志、切换 OpenClash 节点或 `Final`（`DIRECT`/`Proxy`）、在 `/etc/openclash/custom/` 增删分流域名可直接执行，重启 OpenClash 前必须先通过 `SAFE_PATHS=/usr/share/openclash/ui /etc/openclash/clash -t -d /etc/openclash -f /etc/openclash/zju_dorm.yaml` 校验；修改 `/etc/config/{network,firewall,dropbear}`、`zju_keepalive.uc` 或 `/etc/tailscale/` 前必须先向用户二次确认。

经 Tailscale 访问主力 Windows 电脑用 `ssh win`（`100.88.154.95`）；在任意远程计算集群（`zcm6`、`nc-n40`、`BSCC-A8`、`nc-e`、`dghpc` 等）规划、提交、监控或后处理 Slurm/VASP/LAMMPS/n2p2/GPU 作业前，必须先加载 `p-hpc-workflow` skill（含 VASP 监控单实例、集群配额、工作流与环境避坑）。

网页操作在桌面 App（Antigravity App / Codex App）内优先用内置浏览器，仅内置浏览器做不到或无内置浏览器（CLI / 远程）时再走 `p-edge-browser`。

## 软件安装与目录组织

本机为 256 GB SSD，控制体积（大型冷数据、MD 轨迹与全量 Zotero PDF 留在 Windows，不整库复制），并按「成品软件 vs 源码仓库」严格分层：

- **桌面 App**：一律装 `/Applications/`（优先 `brew install --cask`，对全用户生效）；官方发布包核对 sha256，非 App Store 开源 `.app` 若遇隔离提示清 `com.apple.quarantine` 后验版本。
- **成品 CLI**：统一入口仅留 `/opt/homebrew/bin`（Homebrew）与 `~/.local/bin`（单文件直放，多文件便携包本体放 `~/.local/share/<name>` 并软链入口到 `~/.local/bin`），严禁逐软件追加 `PATH` 或新建 `~/mysoft`。
- **Python 环境**：用 `uv` 建在 `~/.local/share/venvs/`（或项目内 `.venv`）。
- **需调试、改代码或 Git 管理的仓库**：全放可见的 `~/workspaces/`（全小写，对齐 Windows `F:\`：`core/` 核心配置与基础库、`research/{projects,ref-notes}` 科研课题与文献笔记、`forks/{modified,upstream}` 二次开发与上游源码、`my-tools/` 自建工具、`scratch/` 运维与临时实验），不藏进 `~/.config` 或 `~/.local`。

## 文件读写

默认使用 UTF-8（LF）编码。

要给用户看的桌面、网页或一次性目检截图，存到当前项目下的 `ai-guide/screenshots/`（文件名以 `<YYYYMMDD>-` 开头）；科研分析结果图归入对应报告目录 `ai-guide/<主题>/figures/` 或论文/组会正式图目录；临时 `_tmp_*` 自检图/脚本放会话 scratch，不散落在 `ai-guide/` 根。

回复里要用户去读某个 Markdown 文件时（待审批的计划、讨论中写的报告、要用户核对的清单），写完用 `open -a Obsidian "<文件路径>"` 打开；只是存档备查的交付文档、执行记录和脚本不打开，在回复末尾列出路径即可。

## Skill 与全局指令规范

自生成的 skill 只保留关键步骤、触发条件、核心命令和陷阱，不记录详细工作进度或一次性修复日志。

用户级 skill 的上游是 `~/workspaces/core/codex-config/skills-using/root/<skill>/`（项目级在 `skills-using/project/`）；`~/.claude/skills`、`~/.agents/skills`、`~/.gemini/config/skills` 只是安装副本，重装即覆盖。改完上游提交推送后，统一用 `python3 ~/workspaces/core/codex-config/scripts/pei_ai_univ_sync.py` 同步三端（仅本机加 `-local`），勿手写复制循环。

全局指令的上游是 `~/workspaces/core/codex-config/codex/AGENTS_mac.md`；`~/.claude/CLAUDE.md`、`~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md` 都是指向它的软链。改全局指令直接改上游文件，不要编辑软链路径，改完在 `codex-config` 提交。

## 交付文档命名与 `ai-guide/` 索引

输出任何交付 / 汇总 / 修改 / 审阅 / 报告 / 任务提示词类 Markdown 文件时，放在 `<project-root>/ai-guide/<subdirectory>/`，文件名统一用：

```text
<YYYYMMDD>-<NN>-<agent>-<subject>.md
```

- `<YYYYMMDD>`：写文件当天日期；`<NN>`：两位补零当日序号（查看目标目录取最大加 1）；`<agent>`：`claude`、`codex`、`agy`、`hermes` 等；`<subject>`：kebab-case 主题短语。
- **同步维护 `ai-guide/README.md`**：在项目 `ai-guide/` 下新增、重命名或归档交付 `.md` 时，顺手更新 `ai-guide/README.md` 对应 1 行（单子目录超 ~15 份时细目下沉到子目录 `README.md`）。它是目录索引，不套用日期命名。
- **专项分析包与资产边界**：单次专项分析的一次性脚本、轻量汇总表与报告附图随 `.md` 放 `ai-guide/<主题>/`（多文件专项建 `<YYYYMMDD>-<subject>/{scripts,data,figures}/`，报告内用相对路径引用）；可复用工程代码放项目顶层 `scripts/`；原始轨迹、波函数及大型 `.npz`/`.dump`/`.dat`/`.tgz` 严禁入 Git。

## 测试 / 对比目录的 README

临时测试或对比时，在同一父目录下建了两个以上子目录，就在父目录写 `README.md` 写明目的与对照组、命名规则、子目录状态表、后处理图与汇总位置，后续同步更新；工作流自动生成的标准子目录（`y_dir/<subdir>`）不用另写。

## Python 环境

优先使用 `uv` 管理 Python 解释器与隔离虚拟环境；默认通用虚拟环境路径：

- Python：`~/.local/share/venvs/pyforai/bin/python`
- pip：`uv pip --python ~/.local/share/venvs/pyforai/bin/python`

`~/.zshrc` 中提供 `aipy`（alias `codexpy`）快捷激活；独立新项目可直接使用 `uv venv` / `uv run`。
