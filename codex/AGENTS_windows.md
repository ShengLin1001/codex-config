# 全局约束

## 回复语言

回复用户用中文；代码、命令、路径和专有名词保持原文。

## 文件删除安全

不要批量删除文件或目录。严禁 `rm -rf`、`rmdir /s`、`rd /s`、`del /s`、`Remove-Item -Recurse`。删除时每次只删一个明确指定的文件路径。批量清理需用户手动操作。

## 平台环境

Windows 11，bash (git-bash/MSYS)。CentOS HPC 平台上，命令缺失或版本过旧时先检查 `module avail`。

在任意远程计算集群（`zcm6`、`nc-n40`、`BSCC-A8`、`nc-e`、`dghpc` 等）规划、提交、监控或后处理 Slurm/VASP/LAMMPS/n2p2/GPU 作业前，必须先加载 `p-hpc-workflow` skill（含 VASP 监控单实例、集群配额、工作流与环境避坑）。

zcm6 出网走反向隧道（本地 7897 → zcm6 37897），由浮屿（`fuyu.exe`，开机自启）的内置插件「SSH 代理隧道」维持并自动重连。不要手动 `ssh zcm6-proxy`，也不要再启动旧的 `pei_ssh_univ_keep_zcm6_proxy`，会和它抢端口；外网不通时先用 `tasklist | grep -i fuyu` 确认浮屿在跑，再看 设置 → 插件 → SSH 代理隧道 里 zcm6 的状态。交互式登录由 `~/.bash_soft_env` 设好 `http_proxy`，但 `ssh zcm6 <命令>` 这类非交互调用不会加载它，需自己 `export http_proxy=http://127.0.0.1:37897 https_proxy=http://127.0.0.1:37897 HTTPS_PROXY=http://127.0.0.1:37897`，否则外网请求会静默超时而不是报错。大写 `HTTPS_PROXY` 不能省：zcm6 上 `git pull/push` 走 ssh 连 GitHub，`~/.ssh/config` 的 ProxyCommand 只读它，漏设时报 `Please make sure you have the correct access rights`，看着像权限问题。

zcm6 上的软件装到 `~/mysoft/tools/<name>/<version>/`，再在 `~/.bash_soft_env` 照已有条目加一行带注释的 `export PATH=...`。不要跑会改 `~/.bashrc` 的官方安装脚本，直接下载发布包并核对 sha256。系统是 CentOS 7（glibc 2.17、内核 3.10），新版二进制可能跑不起来，优先选静态或 musl 构建，装完实测 `--version`。

看 zcm6 上的结构或轨迹不用下载：用 Flow Launcher / 开始菜单 `Programs\自定义工具\OVITO-zcm6.lnk` 或终端命令 `ovito-zcm6`（`C:\Users\louis\.local\bin\ovito-zcm6.cmd`，底层调 `D:\software\sci\Ovito\ovito-zcm6.cmd`，会先开 `127.0.0.1:20022` → ln2:22 转发）启动本机 OVITO，File → Load Remote File 输入 `sftp://zcm6-ovito/<绝对路径>`（不支持 `~`）。OVITO 不认命令行传入的远程地址，替用户打开只能用 `windows-mcp` 点菜单。本机是 OVITO Basic，一次只能显示 1 条 pipeline；多算例同屏对比用 `ovito` Python 跑完多 pipeline 后合并导出单份结构文件，再以单 pipeline 交给 OVITO Basic 查看，并注明是完整轨迹还是末态快照；但查看倾斜晶胞（如倾斜盒 GSFE）轨迹时保持原生倾斜晶胞展示，勿为多算例同屏拼成假正交滑块盒造成结构形态误导。matplotlib 等 X 窗口用 `ssh -Y zcm6`，本机 VcXsrv 已开机自启。

## 软件安装

Windows 软件按主题装到二级目录 `D:\software\<category>\<AppName>\`（现有分类：`ai`、`dev`、`net`、`office`、`sci`、`util`），不直接散放在 `D:\software\` 根目录，也不装 C 盘或 `~/mysoft`。安装形态优先选方便后续自动/一键升级的方式：可用 `winget` 或支持自定义目录并带应用内自更新的安装包（如 NSIS `/D=`、MSI）时优先装安装版，不要为避开 C 盘而默认装不支持自更新的便携 ZIP（仅无安装版或安装器锁死 C 盘时退回便携版）。GitHub 发布的软件优先用 `gh release download` 下载并核对 sha256。便携 GUI 软件落盘 `D:\software\<category>\<AppName>\` 后，默认在 `%APPDATA%\Microsoft\Windows\Start Menu\Programs\` 顺手建 `.lnk` 快捷方式（使 Flow Launcher `Alt+Space` 直接可搜，必要时提示 `reload`）。

经 `ssh macmini` 给 Mac mini 装软件时遵循 `codex/AGENTS_mac.md`：桌面 App 优先 `brew install --cask` 装到 `/Applications/`（先查 `brew info --cask`，勿绕过 Homebrew 手下 `.dmg`），CLI 走 Homebrew 或 `~/.local/bin`；遇需 `sudo` 的 `.pkg`、Mac App Store 版或本机 GUI/钥匙串/TCC 授权时，不要在非交互 SSH 里硬试或换路，直接交回 Mac 本机处理。

## Windows 桌面操作

按顺序选，前一级够用就停：命令行或 API（PowerShell、IMAP 等）→ 网页在桌面 App（Antigravity App / Codex App）内优先用内置浏览器，仅内置浏览器做不到或无内置浏览器（CLI / 远程）时再走 `p-edge-browser` → 桌面应用走 `windows-mcp`（`mcp__windows-mcp__*`，按 UI Automation 元素名称和坐标操作）→ 截图找坐标只作兜底。

命令行优先指不弹窗口的方式（cmdlet、注册表、API）。用 shell 打开 GUI 窗口（`Start-Process ms-settings:...`、`explorer`、`start`）或自己写 UI Automation 脚本驱动界面，同样算操作桌面：先用一句话告诉用户要打开什么，用完关掉自己开的窗口。

第一次调用 `windows-mcp` 前先加载 `p-windows-desktop`：接管、调窗、核验、收尾的顺序和陷阱都在里面。

## 文件读写

默认使用 utf-8 编码。read_file 拒绝 BOM .md 文件，用 terminal cat 读取。

要给用户看的桌面、网页或一次性目检截图，存到当前项目下的 `ai-guide/screenshots/`（文件名以 `<YYYYMMDD>-` 开头），不要只留在 scratchpad 或 Temp；存好后用 `Start-Process <图片路径>`（经 `windows-mcp` 在真实桌面打开）给用户看。科研分析结果图不要放进 `ai-guide/screenshots/`，归入对应报告目录 `ai-guide/<主题>/figures/` 或论文/组会正式图目录；临时 `_tmp_*` 自检图/脚本放会话 scratch，不散落在 `ai-guide/` 根。只给自己核对用的中间截图不受此限。

回复里要用户去读某个 Markdown 文件时（待审批的计划、讨论中写的报告、要用户核对的清单），写完用 Obsidian（`D:\software\office\Obsidian\Obsidian.exe`）打开（优先经 `windows-mcp` 的 `App(mode="launch_executable")` 或 `powershell -NoProfile -File F:\core\pjvasp_package\ssh_utils\pei_ssh_univ_pc_detach.ps1 D:\software\office\Obsidian\Obsidian.exe "<文件路径>"` 脱离进程组启动，避免子 shell 退出连带关窗）；只是存档备查的交付文档、执行记录和脚本不打开，在回复末尾列出路径即可。

## Skill 编写规范

自生成的 skill 只保留关键步骤、触发条件、核心命令和陷阱。不记录详细工作进度、一次性修复记录或面面俱到的细节。skill 是可复用的流程模板，不是工作日志。

用户级 skill 的上游是 `F:\core\codex-config\skills-using\root\<skill>\`（项目级在 `skills-using\project\`）；`~/.claude/skills`、`~/.agents/skills`、`~/.gemini/config/skills` 只是安装副本，重装即覆盖。改完上游 skill / rules / agents / hooks 后在 `codex-config` 提交推送，统一用 `~/mysoft/env/pyenv/pyforai/Scripts/python F:\core\codex-config\scripts\pei_ai_univ_sync.py` 一键同步双端（默认 `win` / `macmini`，`zcm6` 停维按需 `-hosts zcm6`，仅本机加 `-local`），勿手写复制循环。

全局指令的上游是 `F:\core\codex-config\codex\AGENTS_windows.md`；`~/.claude/CLAUDE.md`、`~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md` 都是指向它的软链。改全局指令直接改上游文件，不要编辑软链路径（有些工具保存时会把软链换成普通文件），改完在 `codex-config` 提交。

## 交付文档命名与 `ai-guide/` 索引

输出任何交付 / 汇总 / 修改 / 审阅 / 报告 / 任务提示词类 Markdown 文件时（不限项目，通常放在项目的 `<project-root>/ai-guide/<subdirectory>/` 目录下），文件名统一用：

```text
<YYYYMMDD>-<NN>-<agent>-<subject>.md
```

- `<YYYYMMDD>`：写文件当天日期，如 `20260830`
- `<NN>`：当天序号，两位补零、从 `01` 起；写入前查看目标目录同日期文件，取最大序号加 1，如 `20260830-02-claude-training-set-review.md`
- `<agent>`：产出文档的 agent 名称，如 `claude`、`codex`、`hermes`；无法归属时可省略，用 `<YYYYMMDD>-<NN>-<subject>.md`
- `<subject>`：kebab-case 主题短语，如 `training-set-review`
- **本地唯一文档真源**：从 Windows 本机经 SSH 驱动远端集群产出的交付文档，一律直接落盘在对应本机项目的 `ai-guide/<subdirectory>/`，不再往远端 `ai-guide/` 写。
- **同步维护 `ai-guide/README.md`**：每次在本机项目 `ai-guide/` 下新增、重命名或归档交付 `.md` 时，顺手更新 `ai-guide/README.md` 对应 1 行（只列子目录职责与核心 `.md` 一句话定位，不列散落临时图、数据或脚本；单子目录文档超 ~15 份时，顶层 `README.md` 只列子目录摘要与关键入口，细目下沉到该子目录内的 `README.md`）。它是目录索引，不套用上述日期命名。
- **专项分析包与资产边界**：单次专项分析的一次性脚本、轻量汇总表与报告附图随 `.md` 放 `ai-guide/<主题>/`（多文件专项建 `<YYYYMMDD>-<subject>/{scripts,data,figures}/`，统一用 `figures/` 且报告内用相对路径引用）；可复用工程代码放项目顶层 `scripts/`，论文/组会正式图沿用各项目既有图目录；原始轨迹、波函数及大型 `.npz`/`.dump`/`.dat`/`.tgz` 缓存严禁入 Git。

## 测试 / 对比目录的 README

临时测试或对比时，只要在同一父目录下建了两个以上子目录（不同参数、后缀或命名习惯），就同时在父目录写 `README.md`，写明：

- 目的：在比什么，对照组是哪个
- 命名规则：每个前缀 / 后缀 / 编号的含义
- 子目录表：目录 | 改动的参数 | 状态或结论
- 后处理图和汇总文件的位置

之后增删子目录或得出结论时同步更新；父目录已有 `README.md` 就补充，不覆盖。它是目录索引，不套用上面的交付文档命名；工作流自动生成的标准子目录（`y_dir/<subdir>`）不用另写。

## Python 环境

默认使用以下隔离虚拟环境：

- Python：`~/mysoft/env/pyenv/pyforai/Scripts/python`
- pip：`~/mysoft/env/pyenv/pyforai/Scripts/pip`

在 ~/.bashrc 或者 ~/.bash_soft_env 中预先定义的 alias `aipy` (alias `codexpy`), `dft`, `tem`, `scanscipy` 可以快速切换到对应的虚拟环境。

`pyforai` 为 Python 3.10（禁在 `f-string {...}` 内写反斜杠，先赋变量）；Windows PowerShell 5.1 下禁拼含引号/正则/多行的 `python -c`（引号易被剥离报错），改用单引号 here-string 管道 `@'...'@ | & $py -` 或写会话 scratch `.py`。
