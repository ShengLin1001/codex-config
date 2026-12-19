# 全局约束

## 回复语言

回复用户用中文；代码、命令、路径和专有名词保持原文。

## 文件删除安全

不要批量删除文件或目录。严禁 `rm -rf`、`rmdir /s`、`rd /s`、`del /s`、`Remove-Item -Recurse`。删除时每次只删一个明确指定的文件路径。批量清理需用户手动操作。

## 平台环境

CentOS HPC 平台上，命令缺失或版本过旧时先检查 `module avail`。

在 `zcm6` 或其他远程计算集群规划、提交、监控或后处理 Slurm/VASP/LAMMPS/n2p2/GPU 作业前，必须先加载 `p-hpc-workflow` skill（含 VASP 监控单实例、集群配额、工作流与环境避坑）。

zcm6 上的软件装到 `~/mysoft/tools/<name>/<version>/`，再在 `~/.bash_soft_env` 照已有条目加一行带注释的 `export PATH=...`。不要跑会改 `~/.bashrc` 的官方安装脚本，直接下载发布包并核对 sha256。系统是 CentOS 7（glibc 2.17、内核 3.10），新版二进制可能跑不起来，优先选静态或 musl 构建，装完实测 `--version`。

`git pull/push` 走 ssh 连 GitHub，`~/.ssh/config` 的 ProxyCommand 只读大写 `HTTPS_PROXY`（交互式登录由 `~/.bash_soft_env` 设好）。报 `Please make sure you have the correct access rights` 时先查 `echo $HTTPS_PROXY`，多半是代理没设，不是权限问题。

## 调用用户的 Windows 电脑

`ssh pc` 经反向通道（ln2 `127.0.0.1:38022`）登录用户的 Windows PC，拿到的是完整 shell（cmd.exe），用户的桌面和平时登录好的 Edge 都可用。用户想在本机看结果、开网页时用它：

- 本机 OVITO 打开 zcm6 上的结构或轨迹，不下载：`pcovito <文件> [文件...]`。
- 本机浏览器打开网址：`pcopen <url>`。
- 本机 Obsidian 打开 zcm6 上的 Markdown 文件（自动传到本机 `D:/zcm6-inbox/` 后打开）：`pctypora <文件>`。
- 传文件：`scp file pc:D:/zcm6-inbox/`（取回用 `scp pc:D:/zcm6-inbox/<name> .`）。
- 本机启动其他 GUI 程序，要用 `pcovito` 里的 detach 写法（`powershell -NoProfile -File <pei_ssh_univ_pc_detach.ps1> <命令>`）：Windows sshd 会在 ssh 断开时杀掉会话里启动的所有进程。
- 要在本机跑带 bash 函数的命令（如 `claude -p`），套一层 `"D:\software\dev\Git\usr\bin\bash.exe" -lc "..."`。

报 `connect to host 127.0.0.1 port 38022: Connection refused` 说明 PC 关机或通道未起，告诉用户即可，不要在 zcm6 侧排查。

## 文件读写

默认使用 utf-8 编码。

回复里要用户去读某个 Markdown 文件时（待审批的计划、讨论中写的报告、要用户核对的清单），写完用 `pctypora <文件路径>` 在用户 Windows 本机用 Obsidian 打开；只是存档备查的交付文档、执行记录和脚本不打开，在回复末尾列出路径即可。若 `ssh pc` 通道未起，退回在回复末尾列出路径。

## Skill 编写规范

自生成的 skill 只保留关键步骤、触发条件、核心命令和陷阱。不记录详细工作进度、一次性修复记录或面面俱到的细节。skill 是可复用的流程模板，不是工作日志。

用户级 skill 的上游是 `~/mysoft/pei/codex-config/skills-using/root/<skill>/`（项目级在 `skills-using/project/`）；`~/.claude/skills`、`~/.agents/skills`、`~/.gemini/config/skills` 只是安装副本，重装即覆盖。改完上游提交推送后，本机用 `~/mysoft/env/pyenv/codex/bin/python ~/mysoft/pei/codex-config/scripts/pei_ai_univ_sync.py -local` 同步（三端编排回 Windows 跑不带 `-local`），勿手写复制循环。

全局指令的上游是 `~/mysoft/pei/codex-config/codex/AGENTS_zcm6.md`；`~/.claude/CLAUDE.md`、`~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md` 都是指向它的软链。改全局指令直接改上游文件，不要编辑软链路径（有些工具保存时会把软链换成普通文件），改完在 `codex-config` 提交。

## 交付文档命名与 `ai-guide/` 索引

输出任何交付 / 汇总 / 修改 / 审阅 / 报告 / 任务提示词类 Markdown 文件时（不限项目，通常放在项目的 `<project-root>/ai-guide/<subdirectory>/` 目录下），文件名统一用：

```text
<YYYYMMDD>-<NN>-<agent>-<subject>.md
```

- `<YYYYMMDD>`：写文件当天日期，如 `20260830`
- `<NN>`：当天序号，两位补零、从 `01` 起；写入前查看目标目录同日期文件，取最大序号加 1，如 `20260830-02-claude-training-set-review.md`
- `<agent>`：产出文档的 agent 名称，如 `claude`、`codex`、`hermes`；无法归属时可省略，用 `<YYYYMMDD>-<NN>-<subject>.md`
- `<subject>`：kebab-case 主题短语，如 `training-set-review`
- **本地唯一文档真源**：从 Windows 本机经 SSH 驱动远端集群产出的交付文档，一律直接落盘在对应本机项目的 `ai-guide/<subdirectory>/`；仅在远端直接开独立会话且无对应本机目录时落远端。
- **同步维护 `ai-guide/README.md`**：每次在项目 `ai-guide/` 下新增、重命名或归档交付 `.md` 时，顺手更新 `ai-guide/README.md` 对应 1 行（只列子目录职责与核心 `.md` 一句话定位，不列散落临时图、数据或脚本；单子目录文档超 ~15 份时，顶层 `README.md` 只列子目录摘要与关键入口，细目下沉到该子目录内的 `README.md`）。它是目录索引，不套用上述日期命名。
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

- Python：`~/mysoft/env/pyenv/codex/bin/python`
- pip：`~/mysoft/env/pyenv/codex/bin/python -m pip`

在 ~/.bashrc 或者 ~/.bash_soft_env 中预先定义的 alias `codexpy`, `scanscipy`, `hetbuilderpy`, `dft` 可以快速切换到对应的虚拟环境。

## Git 环境

zcm6 上用本机可用的 Git 和 curl 运行时：

```bash
export PATH=/public3/home/scg6928/mysoft/tools/git/2.43.7/bin:$PATH
export LD_LIBRARY_PATH=/public3/soft/curl/lib:$LD_LIBRARY_PATH
```
