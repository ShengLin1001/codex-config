---
trigger: model_decision
description: zcm6 HPC（public3/amd_512）Slurm/MPI 启动器、VASP/LAMMPS+NNP 踩坑、计价、登录节点规范及工具环境。
---
# zcm6 HPC、VASP 与 LAMMPS+NNP 踩坑

## Slurm、MPI 与计价
- **MPI 启动器**（amd_512）：Intel MPI 程序（VASP、自编 `hdnnp lmp`）用 `srun -n N`；OpenMPI 2.0.4 程序（`nnp-scaling`/`nnp-train`）必须用 `mpirun -np N`（用 `srun` 会起 N 个互不相识的串行进程且不报错，单 rank 可 `srun -N1 -n1 --exact`）。`srun` 用 `-n` 不用 `-np`。
- **Slurm 提交与瞬时故障**：
  - 提交 `pei_lmp_univ_sbatch` 时 `pei_slurm_univ_submit.py` 必加 `-if_use_my_launcher`（否则 128 份嵌套 `srun` 卡死）；本 `slurm/` 目录仍有在队作业（含 COMPLETING，监测除外）时会拒绝补投。
  - `squeue`/`srun` 报 `Unexpected message received` 为瞬时故障，需检查 `returncode` 并重试（判离队至少连续 3 次空输出）。计算节点可嵌套 `sbatch`。
  - 1 核作业约 4 GB 内存，循环画图必 `plt.close(fig)` 防 OOM（exit 137）。
- **计价**：128 核 1 节点·时 = 12.8 元（0.1 元/核时；PJ 口头常按 1 元/核时估，大批量提交前两种口径一并列出）。

## VASP、LAMMPS+NNP 与 pjvasp_package
- **环境**：依赖 `mymetal` 的脚本（含 `pei_slurm_univ_submit.py`）用 `~/mysoft/env/pyenv/dft/bin/python`（`codex` 环境无 `mymetal`）；`sbatch` 脚本先 `source ~/.bash_soft_env` 再激活 `dft`。
- **VASP 坑**：
  - 晶格 >40–50 Å 加 `AMIN = 0.01`（`pei_vasp_univ_monitor_error` 命中 `sloshing` 取消属预期）；多段续算写 `[ -s CONTCAR ] && cp CONTCAR POSCAR`；改 POSCAR 强制重跑须逐个删 `OUTCAR` 和 `CONTCAR`；0 字节 `CHGCAR` 在 `ICHARG=1` 下自动回退无需删。
  - `IBRION=2` 报 `ZBRENT` 退出码仍为 0，判收敛须查 OUTCAR `reached required accuracy`；卡住可改 `IBRION=1`。
  - 拟合二阶导（模量/Cij/HOEC）应变扫描用 `Gamma` 奇数网格，不用 `Auto <N>`；判断平衡看 E(V) 极小值不看 Pulay 应力；`yin_vasp_plot_all` 汇总树软链只放底层 VASP 文件。
  - `mymetal/post/hoec_energy.py`：≥3 阶只用良态最小典型模式子集恰好求解，其余模式作独立交叉检验。
- **LAMMPS+NNP**：`~/mysoft/lammps/lammps/20240829/lammps-stable_29Aug2024_update2/build/lmp`，跑前 `module load mpi/intel/17.0.7-thc` 且 `LD_LIBRARY_PATH=/public3/soft/gcc/12.2/lib64:$LD_LIBRARY_PATH`，用 `srun -n N`。
- **目录与代码架构**：共用逻辑上收 `mymetal/` 与 `lmp_utils/template/`，项目只留参数与薄驱动；带变体子目录的 README 写在直接父目录并标明采用项。

## 登录节点、网络与主机工具
- **登录节点**：跑 numpy 先设 `OMP_NUM_THREADS=1`；遍历数万小文件交计算节点；无任何出站直连（只走 SSH 37897），Node fetch/npx 加 `NODE_USE_ENV_PROXY=1`；inotify 上限 8192，大项目远程开发用 VS Code 勿推 Zed。
- **本机工具**：LibreOffice 7.6.7.2 用 `~/.local/bin/soffice`（加 `HOME=/tmp`）；查 Hermes 历史用 `~/.hermes/hermes-agent/venv/bin/python` 只读打开 `~/.hermes/state.db`（系统 sqlite3 3.7 太旧）；`ssh pc` 与 `ssh BSCC-A8` 已有配置勿动密钥（BSCC-A8 需 `HTTPS_PROXY`，`rsync` 排除 `CHG`/`CHGCAR`）。
