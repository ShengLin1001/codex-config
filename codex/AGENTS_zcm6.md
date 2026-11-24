# 全局约束

## 回复语言

回复用户用中文；代码、命令、路径和专有名词保持原文。

## 文件删除安全

不要批量删除文件或目录。严禁 `rm -rf`、`rmdir /s`、`rd /s`、`del /s`、`Remove-Item -Recurse`。删除时每次只删一个明确指定的文件路径。批量清理需用户手动操作。

## 平台环境

CentOS HPC 平台上，命令缺失或版本过旧时先检查 `module avail`。

zcm6 上的软件装到 `~/mysoft/tools/<name>/<version>/`，再在 `~/.bash_soft_env` 照已有条目加一行带注释的 `export PATH=...`。不要跑会改 `~/.bashrc` 的官方安装脚本，直接下载发布包并核对 sha256。系统是 CentOS 7（glibc 2.17、内核 3.10），新版二进制可能跑不起来，优先选静态或 musl 构建，装完实测 `--version`。

`git pull/push` 走 ssh 连 GitHub，`~/.ssh/config` 的 ProxyCommand 只读大写 `HTTPS_PROXY`（交互式登录由 `~/.bash_soft_env` 设好）。报 `Please make sure you have the correct access rights` 时先查 `echo $HTTPS_PROXY`，多半是代理没设，不是权限问题。

## 调用用户的 Windows 电脑

`ssh pc` 经反向通道（ln2 `127.0.0.1:38022`）登录用户的 Windows PC，拿到的是完整 shell（cmd.exe），用户的桌面和平时登录好的 Edge 都可用。用户想在本机看结果、开网页时用它：

- 本机 OVITO 打开 zcm6 上的结构或轨迹，不下载：`pcovito <文件> [文件...]`。
- 本机浏览器打开网址：`pcopen <url>`。
- 本机 WordCraft 打开 zcm6 上的 Markdown 文件（自动传到本机 `D:/zcm6-inbox/` 后打开）：`pctypora <文件>`。
- 传文件：`scp file pc:D:/zcm6-inbox/`（取回用 `scp pc:D:/zcm6-inbox/<name> .`）。
- 本机启动其他 GUI 程序，要用 `pcovito` 里的 detach 写法（`powershell -NoProfile -File <pei_ssh_univ_pc_detach.ps1> <命令>`）：Windows sshd 会在 ssh 断开时杀掉会话里启动的所有进程。
- 要在本机跑带 bash 函数的命令（如 `claude -p`），套一层 `"D:\Program Files\Git\usr\bin\bash.exe" -lc "..."`。

报 `connect to host 127.0.0.1 port 38022: Connection refused` 说明 PC 关机或通道未起，告诉用户即可，不要在 zcm6 侧排查。

## Slurm 作业提交

账号上限：在队作业最多 70 个、总核数最多 70×128 = 8960（`sacctmgr show assoc user=$USER`）。多节点作业同样占这个上限，规划并发时按“作业数 × 每作业节点数 ≤ 70”估算。

- 首选通用提交引擎 `pei_slurm_univ_submit.py`（`-list_presets` 看预设；默认只生成脚本，加 `-if_sbatch` 才提交）。它自带在队闸门（65）、去重和失败重试。工作流只建目录，提交另走它。
- 通用引擎确实表达不了时，才直接提交现成的 `sub.*`，且用 `pei_slurm_univ_sbatch_retry sub.*` 代替裸 `sbatch`，同样受闸门保护。

## 作业监控

监控作业统一在 `~/mywork/monitor/<engine>/`（`vasp`、`lammps`、`n2p2` 等，每个引擎一个子目录）里提交 `sub.monitor.sh`，`slurm-*.out` 就落在同一个目录。

- 每次提交 VASP 作业，等作业入队后都要确认监控在队：`squeue -u $USER -h -n sub.monitor.sh` 输出为空时，进 `~/mywork/monitor/vasp/` 用 `pei_slurm_univ_sbatch_retry sub.monitor.sh` 提交。它运行 `pei_vasp_univ_monitor_error`（`-h` 看用法），每 60 s 扫一遍本用户所有作业的 stdout，命中 `errorkeywords` 就 `scancel`；队列里只剩它自己时会自行退出，所以不能只在第一批作业时提交一次。
- 同一时间只保留一个监控：每个监控只跳过自己的作业号，两个同时在队时会把对方当成在跑的作业，谁都不会退出。
- 发现监控没拦住、作业报错后仍在空跑浪费机时的情况，先向用户说明报错特征和拟加入的关键词，用户同意后再改监控脚本源码，并在 `pjvasp_package` 提交。
- 其他引擎还没有通用监控：作业开始运行后，先看 stdout 的前几步，确认正常再交差；要新写监控脚本，也先征得用户同意。

## 材料计算工作流

算物性（Cij、HOEC、EOS、stretch、NEB、GSFE、表面能、收敛测试等）先用已有工作流：`compgen -c | grep -E '^pei_(vasp|lmp)_run_'` 列出入口，`-h` 看用法，部分支持 `-calc vasp|lammps` 切换引擎；源码在 `~/mysoft/pei/pjvasp_package`。确需新增或扩充时，沿用同一目录布局和 `pei_vasp_run_*` / `pei_vasp_plot_*` 配对，代码按 `p-code-style`。

```text
<root>/y_full_relax/                 # 弛豫好的参考结构，各工作流的起点
<root>/y_<workflow>/                 # 工作流目录；后处理文件和图写在这一层
<root>/y_<workflow>/y_dir/<subdir>/  # 逐个计算子目录；提交引擎按 y_dir 发现
```

前缀：目录沿用 Binglun Yin 原仓库的 `y_`，新工作流也叫 `y_<workflow>`（如 `y_neb`、`y_hoec_energy`）；`pei_vasp_univ_post` / `pei_lmp_univ_post` 的标准文件是 `y_post_*`；新写的后处理输出一律用 `p_`（如 `p_post_*.txt`、`p_post_*.pdf`、`p_neb.dat`）。

分析工作流结果前，先在 `<root>` 跑配套后处理（`pei_vasp_plot_all -<workflow>` 或对应的 `pei_vasp_plot_*`），让图和 `p_post_*` 落盘，再基于这些文件分析；汇报时附上图的路径，保证用户看到的是同一张图。没有配套后处理的工作流，补写的后处理也落到工作流目录这一层。

## 文件读写

默认使用 utf-8 编码。

回复里要用户去读某个 Markdown 文件时（待审批的计划、讨论中写的报告、要用户核对的清单），写完用 `pctypora <文件路径>` 在用户 Windows 本机用 WordCraft 打开；只是存档备查的交付文档、执行记录和脚本不打开，在回复末尾列出路径即可。若 `ssh pc` 通道未起，退回在回复末尾列出路径。

## Skill 编写规范

自生成的 skill 只保留关键步骤、触发条件、核心命令和陷阱。不记录详细工作进度、一次性修复记录或面面俱到的细节。skill 是可复用的流程模板，不是工作日志。

用户级 skill 的上游是 `~/mysoft/pei/codex-config/skills-using/`；`~/.claude/skills`、`~/.agents/skills` 只是安装副本，重装即覆盖。改 skill 先改上游，再同步到安装副本。

全局指令的上游是 `~/mysoft/pei/codex-config/codex/AGENTS_zcm6.md`；`~/.claude/CLAUDE.md`、`~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md` 都是指向它的软链。改全局指令直接改上游文件，不要编辑软链路径（有些工具保存时会把软链换成普通文件），改完在 `codex-config` 提交。

## 交付文档命名

输出任何交付 / 汇总 / 修改 / 审阅 / 报告 / 任务提示词类 Markdown 文件时（不限项目，通常放在项目的 `<project-root>/ai-guide/<subdirectory>/` 目录下），文件名统一用：

```text
<YYYYMMDD>-<NN>-<agent>-<subject>.md
```

- `<YYYYMMDD>`：写文件当天日期，如 `20260830`
- `<NN>`：当天序号，两位补零、从 `01` 起；写入前查看目标目录同日期文件，取最大序号加 1，如 `20260830-02-claude-training-set-review.md`
- `<agent>`：产出文档的 agent 名称，如 `claude`、`codex`、`hermes`；无法归属时可省略，用 `<YYYYMMDD>-<NN>-<subject>.md`
- `<subject>`：kebab-case 主题短语，如 `training-set-review`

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
