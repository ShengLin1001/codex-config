---
name: p-hpc-workflow
description: "ALWAYS invoke BEFORE planning, submitting, monitoring, troubleshooting, or post-processing HPC / Slurm / VASP / LAMMPS / n2p2 / GPU compute jobs on ANY remote cluster (zcm6, nc-n40, BSCC-A8, nc-e, dghpc, etc.), whether running locally via ssh or directly on the server. Do NOT run sbatch / salloc / pei_slurm_* / pei_vasp_* / pei_lmp_* / nnp-train / nnp-scaling without loading this skill first. 触发：超算、集群、远程提交、zcm6、nc-n40、BSCC-A8、nc-e、dghpc、提交作业、sbatch、salloc、squeue、VASP 监控、Slurm、LAMMPS、n2p2、机时估算、后处理、pei_vasp、pei_lmp、pei_slurm。"
---

# P HPC Workflow

在本地经 SSH 驱动远端集群或在集群本机执行 Slurm / VASP / LAMMPS / n2p2 / GPU 计算任务时遵守以下规范。本 skill 覆盖所有远程计算集群，不限于 `zcm6`。

## 通用超算原则（所有集群）

- **非交互 SSH 环境**：`ssh <host> '<cmd>'` 不加载交互式登录配置（`~/.bashrc` / `~/.bash_soft_env`）；需要模块、venv、代理或新版工具时须在命令内显式 `source` 或写全路径。脚本调 Windows `ssh.exe` 加 `-o BatchMode=yes -o LogLevel=ERROR`。
- **先核实再提交（跨集群防错套）**：面向非 `zcm6` 或不熟悉集群，提交前先查 `sinfo`、`sacctmgr show assoc user=$USER`、`module avail`、磁盘配额与计算节点出网策略；绝不把 `zcm6` 的 `amd_512`、128 核配比或 `pei_*` 路径硬套到其他集群。
- **审批与数据保护**：大批量作业、冒烟测试或新集群上机前，先给出目录、核时/卡时与费用估算，经 PJ 批准后再提交；新算例建独立目录，不覆盖或批量删除已有计算数据。
- **监控纪律**：有通用监控脚本的集群（如 `zcm6` VASP），每次新批作业入队后必核查并维持**唯一**监控实例；无通用监控的集群或引擎，作业起跑后先查 stdout 前几步确认无瞬崩再交差。新增监控脚本或修改监控源码前先征得 PJ 同意。
- **Slurm 瞬态故障**：`sbatch`/`squeue`/`srun`/`mpirun` 报 `Unexpected message received` 或通信抖动属瞬时故障，必查 `returncode` 并重试（判离队至少连续 3 次空输出）；写提交/轮询脚本同时加载 `p-code-style`（遵循 99×10 s 重试与“已提交不重投”铁律）。

## 集群差异与红线

### `zcm6`（并行云 ZC-M6，`public3` / `amd_512`，主力 CPU / VASP / LAMMPS+NNP）

- **配额与计价**：账号在队最多 **70 作业**、总核数 70×128 = 8960（`sacctmgr show assoc user=$USER`）；多节点作业按“作业数 × 每作业节点数 ≤ 70”估算并发。计价为 128 核 1 节点·时 = 12.8 元（0.1 元/核时；PJ 口头常按 1 元/核时估，大批量提交前**两种口径一并列出**）。1 核约 4 GB 内存，循环画图必 `plt.close(fig)` 防 OOM（exit 137）。
- **作业提交**：
  - 首选通用提交引擎 `pei_slurm_univ_submit.py`（`-list_presets` 看预设；默认只生成脚本，加 `-if_sbatch` 才提交；自带在队闸门 65、去重和失败重试；工作流只建目录，提交另走它）。
  - 提交 `pei_lmp_univ_sbatch` 时 `pei_slurm_univ_submit.py` 必加 `-if_use_my_launcher`（否则 128 份嵌套 `srun` 卡死）；本 `slurm/` 目录仍有在队作业（含 `COMPLETING`，监控除外）时会拒绝补投。
  - 通用引擎表达不了时再直接提交现成 `sub.*`，且用 `pei_slurm_univ_sbatch_retry sub.*` 代替裸 `sbatch`（同样受闸门保护）。计算节点可嵌套 `sbatch`。
- **作业监控（VASP 强约束）**：
  - 监控作业统一在 `~/mywork/monitor/<engine>/`（`vasp`、`lammps`、`n2p2`）提交 `sub.monitor.sh`，`slurm-*.out` 落同目录。
  - **每次提交 VASP 作业入队后都要确认监控在队**：`squeue -u $USER -h -n sub.monitor.sh` 输出为空时，进 `~/mywork/monitor/vasp/` 用 `pei_slurm_univ_sbatch_retry sub.monitor.sh` 提交。它运行 `pei_vasp_univ_monitor_error`（`-h` 看用法），每 60 s 扫一遍本用户所有作业 stdout，命中 `errorkeywords` 即 `scancel`；队列里只剩它自己时会自行退出，不能只在第一批提交一次。
  - **单实例铁律**：同一时间只保留一个监控——**严禁自创监控名（如 `*_vasp_mon`）或与 `sub.monitor.sh` 并存**；每个监控只跳过自身作业号，两个监控同时在队会互相视作活跃作业而永不退出。
  - 监控漏拦报错空跑时，先向 PJ 说明报错特征与拟加关键词，获同意后再改监控脚本源码并在 `pjvasp_package` 提交。
- **MPI 启动器（`amd_512`）**：Intel MPI（VASP、自编 `hdnnp lmp`）用 `srun -n N`；OpenMPI 2.0.4（`nnp-scaling`/`nnp-train`）必须用 `mpirun -np N`（用 `srun` 会起 N 个互不相识的串行进程且不报错，单 rank 可 `srun -N1 -n1 --exact`）。`srun` 用 `-n` 不用 `-np`。
- **Python、Git、代理与 LAMMPS+NNP 环境**：
  - 非交互 SSH 先 `source ~/.bash_soft_env`；出网/GitHub 另需 `export http_proxy=http://127.0.0.1:37897 https_proxy=http://127.0.0.1:37897 HTTPS_PROXY=http://127.0.0.1:37897`（大写 `HTTPS_PROXY` 决定 `~/.ssh/config` ProxyCommand；Node fetch/npx 加 `NODE_USE_ENV_PROXY=1`）。
  - 依赖 `mymetal` 的脚本（含 `pei_slurm_univ_submit.py`）用 `~/mysoft/env/pyenv/dft/bin/python`（`codex` 环境无 `mymetal`），`sbatch` 脚本先 `source ~/.bash_soft_env` 再激活 `dft`；通用 Python 用 `~/mysoft/env/pyenv/codex/bin/python`（`codexpy`）。
  - 新版 Git 2.43.7（系统自带 1.8.3 无 `-C`）：`export PATH=/public3/home/scg6928/mysoft/tools/git/2.43.7/bin:$PATH` 且 `export LD_LIBRARY_PATH=/public3/soft/curl/lib:$LD_LIBRARY_PATH`。
  - LAMMPS+NNP：`~/mysoft/lammps/lammps/20240829/lammps-stable_29Aug2024_update2/build/lmp`，跑前 `module load mpi/intel/17.0.7-thc` 且 `LD_LIBRARY_PATH=/public3/soft/gcc/12.2/lib64:$LD_LIBRARY_PATH`，用 `srun -n N`。
- **登录节点与本机工具**：跑 numpy 先设 `OMP_NUM_THREADS=1`；遍历数万小文件交计算节点；无直连外网；inotify 上限 8192（大项目远程开发用 VS Code 勿推 Zed）；LibreOffice 用 `HOME=/tmp ~/.local/bin/soffice`；查 Hermes 历史用 `~/.hermes/hermes-agent/venv/bin/python` 只读打开 `~/.hermes/state.db`；`ssh pc` 与 `ssh BSCC-A8` 勿动密钥。

### `nc-n40`（宁夏超算云 RTX 4090 GPU）

- **存储红线**：家目录 `~`（`/HOME/scw6f2o`）配额仅 **1 GB**，严禁放软件或数据；工作与软件一律放 `~/run`（`/data/run01/scw6f2o`，300 GB）或高速盘 `~/ssd`。conda 内 `pip install` 严禁加 `--user`。
- **网络边界**：登录节点 `ln01` 可直连外网，**计算节点不能联网**；所有依赖、数据集与模型权重须在 `ln01` 备齐后再提交作业。
- **调度与配比**：`gpu` 与 `gpu_4090` 均为 RTX 4090（24 GB，每节点 8 卡），固定配比 **1 GPU : 6 CPU : 60 GB**，**不支持超核**（`nproc × nthreads ≤ 6 × 卡数`），GPU 队列禁纯 CPU 作业。单机提交 `sbatch -p gpu_4090 --gpus=1 ./run.sh`，多机提交用 `-N <M> -p gpu_4090 --gres=gpu:8 --qos=gpugpu`（跨机 NCCL 设 `NCCL_IB_DISABLE=0`、`NCCL_IB_HCA=mlx5_bond_0`、`NCCL_SOCKET_IFNAME=bond0`、`NCCL_IB_GID_INDEX=3`）。
- **禁 `salloc` 与监控**：严禁 `salloc`（程序结束或断网不会自动释放，会空烧卡时），测试与生产一律走 `sbatch`；实时查 GPU 利用率用 `parajobs`；小文件集可无压缩打包后作业启动时解到 `/dev/shm`（单卡 ≤60 GB、8 卡 ≤400 GB）。

### 其他集群速查

- **`BSCC-A8`（并行云中卫）**：ParaCloud 网关不读 `~/.ssh/authorized_keys`，公钥须在 ParaApp 网页控制台注册；从 `zcm6` 连它须走 `HTTPS_PROXY` 隧道；跨机 `rsync` 务必 `--exclude='CHG' --exclude='CHGCAR'`。
- **`nc-e`（并行云 `v5_192`，48 核，教学/复现）**：无外网直连、系统 git 1.8.3；写文件前先与 PJ 确认路径，不碰学生目录 `~/tutorial-au-n2p2-main`。
- **`dghpc`（电光云浙江）**：平台 RSA 密钥 30 天过期（需网页重置替换 `~/.ssh/dghpc_dg005238`）；多登录节点分属两套主机密钥，保持 `~/.ssh/config` 的 `UpdateHostKeys no`。

## 材料计算工作流（`pjvasp_package` / `mymetal`）

- 算物性（Cij、HOEC、EOS、stretch、NEB、GSFE、表面能、收敛测试等）先查已有工作流：`compgen -c | grep -E '^pei_(vasp|lmp)_run_'`（`-h` 看用法，部分支持 `-calc vasp|lammps`）；源码在 `~/mysoft/pei/pjvasp_package`（本地 `F:\core\pjvasp_package`）。
- 新增或扩充沿用同一布局与 `pei_vasp_run_*` / `pei_vasp_plot_*` 配对，共用逻辑上收 `mymetal/` 与 `lmp_utils/template/`，项目只留参数与薄驱动（代码按 `p-code-style`）。

```text
<root>/y_full_relax/                 # 弛豫好的参考结构，各工作流的起点
<root>/y_<workflow>/                 # 工作流目录；后处理文件和图写在这一层
<root>/y_<workflow>/y_dir/<subdir>/  # 逐个计算子目录；提交引擎按 y_dir 发现
```

- **前缀**：目录沿用 `y_`（如 `y_neb`、`y_hoec_energy`）；`pei_vasp_univ_post` / `pei_lmp_univ_post` 标准输出为 `y_post_*`；新写的后处理输出一律 `p_`（如 `p_post_*.txt`、`p_post_*.pdf`、`p_neb.dat`）。
- **先落盘后分析**：分析结果前先在 `<root>` 跑配套后处理（`pei_vasp_plot_all -<workflow>` 或对应 `pei_vasp_plot_*`），让图和 `p_post_*` 落盘后再分析并附路径；无配套后处理时补写的脚本输出也落到工作流目录一层。

## VASP 通用避坑

- 晶格 >40–50 Å 加 `AMIN = 0.01`（`pei_vasp_univ_monitor_error` 命中 `sloshing` 取消属预期）；多段续算写 `[ -s CONTCAR ] && cp CONTCAR POSCAR`；改 `POSCAR` 强制重跑须逐个删 `OUTCAR` 和 `CONTCAR`；0 字节 `CHGCAR` 在 `ICHARG=1` 下自动回退无需删。
- `IBRION=2` 报 `ZBRENT` 退出码仍为 0，判收敛须查 `OUTCAR` 的 `reached required accuracy`；卡住可改 `IBRION=1`。
- 拟合二阶导（模量/Cij/HOEC）应变扫描用 `Gamma` 奇数网格，不用 `Auto <N>`；判平衡看 E(V) 极小值不看 Pulay 应力；`yin_vasp_plot_all` 汇总树软链只放底层 VASP 文件。
- `mymetal/post/hoec_energy.py`：≥3 阶只用良态最小典型模式子集恰好求解，其余模式作独立交叉检验。
