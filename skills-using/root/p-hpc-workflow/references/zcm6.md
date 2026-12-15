# `zcm6` 专有环境与红线（并行云 ZC-M6，`public3` / `amd_512`）

## 配额、计价与内存

- **账号上限**：在队最多 **70 作业**、总核数 70×128 = 8960（`sacctmgr show assoc user=$USER`）；多节点作业按“作业数 × 每作业节点数 ≤ 70”估算并发；`pei_slurm_univ_submit.py` 内置在队闸门 65。
- **计价双口径与账单核对**：128 核 1 节点·时 = 12.8 元（0.1 元/核时）；PJ 口头常按 1 元/核时估，大批量提交前**两种口径一并列出**。并行云（`zcm6`/`nc-n40`）CPU 核时账单按自然日 00:00 切分跨日作业、T+1 出账，对账须按 00:00 截断 `sacct` 区间逐日比对。
- **内存与嵌套**：1 核作业约 4 GB 内存，循环画图必 `plt.close(fig)` 防 OOM（exit 137）。计算节点可嵌套 `sbatch`。
- **并行性价比基准**：中等 k 点密集体系（如 12 原子 GSFE）优先用 `amd_512 mixed` 节点 `1N×32c`（`KPAR=8, NCORE=4`，注释 `NPAR`），实测较 `128c` 整节点省 ~56% 核时且少排队。

## VASP 监控固定入口

- 监控目录统一在 `~/mywork/monitor/<engine>/`（`vasp`、`lammps`、`n2p2`），提交 `sub.monitor.sh`，`slurm-*.out` 落同目录。
- 每次提交 VASP 作业入队后必查 `squeue -u $USER -h -n sub.monitor.sh`；为空时进 `~/mywork/monitor/vasp/` 用 `pei_slurm_univ_sbatch_retry sub.monitor.sh` 提交（运行 `pei_vasp_univ_monitor_error`，60 s 轮询 stdout，命中 `errorkeywords` 即 `scancel`，仅剩自身时退出）。
- 严禁自创监控名（如 `*_vasp_mon`）与 `sub.monitor.sh` 并存。

## MPI 启动器（`amd_512`）

- **Intel MPI**（VASP、自编 `hdnnp lmp`）：用 `srun -n N`。
- **OpenMPI 2.0.4**（`nnp-scaling` / `nnp-train`）：必须用 `mpirun -np N`（用 `srun` 会起 N 个互不相识的串行进程且不报错；单 rank 可用 `srun -N1 -n1 --exact`）。
- `srun` 用 `-n` 不用 `-np`。
- **LOBSTER（`lobster-5.1.1`，OpenMP 非 MPI）**：严禁用 `srun -n N` 启动（会拉起 N 个独立进程同时写同一 `lobsterout` 导致输出重复 N 遍）；须不加 `srun`、单进程设 `OMP_NUM_THREADS=4`（或所需线程数）直接运行 `lobster-5.1.1`。

## 非交互 SSH、Python、Git、代理与 LAMMPS+NNP

- **非交互 SSH 与新客户端公钥**：先 `source ~/.bash_soft_env`；出网或 GitHub 另需 `export http_proxy=http://127.0.0.1:37897 https_proxy=http://127.0.0.1:37897 HTTPS_PROXY=http://127.0.0.1:37897`（大写 `HTTPS_PROXY` 决定 `~/.ssh/config` ProxyCommand；Node fetch/npx 加 `NODE_USE_ENV_PROXY=1`）。新客户端接入并行云（`zcm6`/`nc-n40`）须在官网「个人中心 → SSH 密钥管理」登记公钥（仅追加节点 `authorized_keys` 会被跳板网关拒登）。
- **Python venv**：依赖 `mymetal` 的脚本（含 `pei_slurm_univ_submit.py`）用 `~/mysoft/env/pyenv/dft/bin/python`（`codex` 环境无 `mymetal`），`sbatch` 脚本先 `source ~/.bash_soft_env` 再激活 `dft`；通用 Python 用 `~/mysoft/env/pyenv/codex/bin/python`（`codexpy`）。
- **新版 Git 2.43.7**（系统自带 1.8.3 无 `-C`）：
  ```bash
  export PATH=/public3/home/scg6928/mysoft/tools/git/2.43.7/bin:$PATH
  export LD_LIBRARY_PATH=/public3/soft/curl/lib:$LD_LIBRARY_PATH
  ```
- **LAMMPS+NNP**：`~/mysoft/lammps/lammps/20240829/lammps-stable_29Aug2024_update2/build/lmp`，跑前 `module load mpi/intel/17.0.7-thc` 且 `LD_LIBRARY_PATH=/public3/soft/gcc/12.2/lib64:$LD_LIBRARY_PATH`，用 `srun -n N`。

## 登录节点与主机工具

- 登录节点跑 numpy 先设 `OMP_NUM_THREADS=1`；遍历数万小文件交计算节点；无直连外网（只走 37897 隧道）；inotify 上限 8192（大项目远程开发用 VS Code 勿推 Zed）。
- LibreOffice 7.6.7.2 用 `HOME=/tmp ~/.local/bin/soffice`；查 Hermes 历史用 `~/.hermes/hermes-agent/venv/bin/python` 只读打开 `~/.hermes/state.db`（系统 sqlite3 3.7 太旧）；`ssh pc` 与 `ssh BSCC-A8` 已有配置勿动密钥。
