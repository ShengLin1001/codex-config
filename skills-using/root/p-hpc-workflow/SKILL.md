---
name: p-hpc-workflow
description: "ALWAYS invoke BEFORE connecting to or operating remote servers/clusters via ssh/scp/rsync, or planning, submitting, monitoring, troubleshooting, or post-processing HPC / Slurm / VASP / LAMMPS / n2p2 / GPU compute jobs (locally via ssh or directly on the server). Do NOT run ssh/scp/rsync or sbatch / salloc / pei_slurm_* / pei_vasp_* / pei_lmp_* / nnp-train / nnp-scaling without loading this skill first. 触发：超算、集群、远程提交、ssh、scp、rsync、zcm6、nc-n40、BSCC-A8、nc-e、dghpc、提交作业、sbatch、salloc、squeue、VASP 监控、Slurm、LAMMPS、n2p2、机时估算、后处理、pei_vasp、pei_lmp、pei_slurm。"
---

# P HPC Workflow

在本地经 SSH 驱动远端集群或在集群本机执行 Slurm / VASP / LAMMPS / n2p2 / GPU 计算任务时遵守以下共性规范，并按目标集群按需读取对应的 `references/` 上下文。

## 集群上下文路由（按需读取）

| 目标主机 / 场景 | 必读参考文件 |
|---|---|
| `zcm6`（并行云 ZC-M6，主力 CPU / VASP / LAMMPS+NNP） | 先读 `references/zcm6.md`（配额/计价/MPI/监控入口/venv/Git/代理/登录节点） |
| `nc-n40`（宁夏超算云 RTX 4090 GPU） | 先读 `references/nc-n40.md`（`~` 1 GB 红线/离线计算节点/1 GPU:6 CPU:60 GB/禁 `salloc`/`parajobs`/NCCL） |
| `BSCC-A8` / `nc-e` / `dghpc` | 先读 `references/other-clusters.md` |
| 非超算主机（`mac` / VPS / 中转机等） | 仅遵守下方非交互 SSH 纪律即可，**无需**读上述集群参考 |
| 陌生或新接入集群 | 提交前先查 `sinfo`、`sacctmgr show assoc user=$USER`、`module avail`、磁盘配额与计算节点出网策略；绝不把 `zcm6` 的分区、128 核配比或路径硬套过去 |

## 通用超算原则与作业提交（跨集群）

- **非交互 SSH 环境**：`ssh <host> '<cmd>'` 不加载交互式登录配置（`~/.bashrc` / `~/.bash_soft_env`）；需要模块、venv、代理或新版工具时须在命令内显式 `source` 或写全路径。Windows 调 `ssh.exe` 加 `-o BatchMode=yes -o LogLevel=ERROR`。
- **审批与数据保护**：大批量作业、冒烟测试或新集群上机前，先给出目录、核时/卡时与费用估算，经 PJ 批准后再提交；新算例建独立目录，不覆盖或批量删除已有计算数据。
- **提交前参数对齐与并行资源核查**：准备任何 VASP / LAMMPS 算例或报批单前，须主动核对两类清单并在报批单显式列出：① **物理参数对齐**——逐项对照项目既有模板与前序同类计算（VASP 的 `INCAR`/`KPOINTS`/`POTCAR`，LAMMPS 的 `in.*`/势文件/步长/边界与系综），写明完全一致项与有意改动项及理由；② **并行资源合理性**——对照历史实测基准核查 VASP 节点/核数与 `KPAR`/`NCORE`（防误留 `NPAR`、`LELF=T` 禁 `KPAR>1`、长胞 `>30 Å` 告警/`>40 Å` 强加 `AMIN=0.01`），以及 LAMMPS 单算例核数（防小体系多 rank 通信拖垮或域分解崩溃）、`processors` 网格与**含真空层/裂纹/自由面等非均匀体系并行时是否需要 `balance` / `fix balance` 负载均衡**。凡目标尺度或并行配比**查无历史实测基准**，只许在报批单标红并提议先跑小规模测试，**严禁未经 PJ 同意擅自提交任何测试作业**。
- **统一提交引擎（`pei_slurm_univ_submit.py`）**：
  - 首选 `pei_slurm_univ_submit.py`（`-list_presets` / `-show_preset <name>` 看预设；默认只生成脚本，加 `-if_sbatch` 才提交；自带在队闸门、去重 `--comment` 标签与失败重试；工作流只建目录，提交另走它）。
  - **接入新集群**：优先在 `pei_slurm_univ_submit.py` 中扩充 `MODULE_BLOCKS` 与 `PRESETS`（复用同一提交引擎），而不是各处手写一次性提交脚本。
  - 提交 `pei_lmp_univ_sbatch` 时必加 `-if_use_my_launcher`（防嵌套 `srun` 卡死）；本 `slurm/` 目录仍有在队作业（含 `COMPLETING`，监控除外）时会拒绝补投。
  - 通用引擎表达不了的个别现成 `sub.*`，用 `pei_slurm_univ_sbatch_retry sub.*` 代替裸 `sbatch`（同样受闸门保护）。
- **Slurm 瞬态故障**：`sbatch`/`squeue`/`srun`/`mpirun` 报 `Unexpected message received` 或通信抖动属瞬时故障，必查 `returncode` 并重试（判离队至少连续 3 次空输出）；编写提交/轮询脚本同时加载 `p-code-style`（遵循 99×10 s 重试与“已提交不重投”铁律）。

## 通用作业监控纪律（跨集群）

- **统一框架**：通用监控启动器为 `pei_slurm_univ_monitor_error -<engine>`（通过环境变量 `PEI_MONITOR_PARTITION`、`PEI_MONITOR_JOBNAME`、`PEI_MONITOR_DIR` 适配不同集群的分区、作业名与独立落盘目录，不混入算例目录；`zcm6` 历史固定入口见 `references/zcm6.md`）。
- **每次提交 VASP 作业入队后必查监控**：确认 `squeue -u $USER -h -n <监控作业名>` 非空，为空时立即提交；监控在队列只剩自身时会自行退出，不能只在第一批提交一次。
- **单实例铁律**：同一集群同一时间只保留**一个**监控作业——**严禁自创监控名（如 `*_vasp_mon`）或与标准监控并存**；每个监控只跳过自身 `$SLURM_JOB_ID`，两个监控同时在队会互相视作活跃作业而永不退出。
- **改词与新写监控需审批**：发现监控漏拦报错仍在空跑时，先向 PJ 说明报错特征与拟加关键词，获同意后再改监控源码并在 `pjvasp_package` 提交；尚无通用监控的引擎或集群，作业起跑后先查 stdout 前几步确认无瞬崩再交差，新写监控脚本同样先征得 PJ 同意。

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
- **跨端取数与核心图拉回**：轻量/中等统计优先由本地单脚本经非交互 `ssh` 提取轻量汇总表回本地 `ai-guide/<主题>/data/` 后本地出图（避免双份脚本漂移）；重型 Slurm 后处理留在远端 `<workdir>/slurm/` 原位跑，凡被本地报告、论文或组会作为结论依据引用的关键图与汇总表，交付收尾须 `scp` 拉回对应本地目录并改用相对路径引用。

## VASP 通用避坑

- 全三边检查晶格 `>30 Å` 告警、`>40 Å` 强制加 `AMIN = 0.01`（`pei_vasp_univ_monitor_error` 命中 `sloshing` 取消属预期）；多段续算写 `[ -s CONTCAR ] && cp CONTCAR POSCAR`；改 `POSCAR` 强制重跑须逐个删 `OUTCAR` 和 `CONTCAR`；0 字节 `CHGCAR` 在 `ICHARG=1` 下自动回退无需删。
- `IBRION=2` 报 `ZBRENT` 退出码仍为 0，判收敛须查 `OUTCAR` 的 `reached required accuracy`；卡住可改 `IBRION=1`。
- 拟合二阶导（模量/Cij/HOEC）应变扫描用 `Gamma` 奇数网格，不用 `Auto <N>`；判平衡看 E(V) 极小值不看 Pulay 应力；`yin_vasp_plot_all` 汇总树软链只放底层 VASP 文件。
- `mymetal/post/hoec_energy.py`：≥3 阶只用良态最小典型模式子集恰好求解，其余模式作独立交叉检验。
- 开启 `LELF = .TRUE.`（如 `544-yin` `elf.F`）时**严禁 `KPAR > 1`**（会直接报错）。
- **CI-NEB 预优化与优化器选型**：大体系 DFT CI-NEB 前优先用廉价势（EAM/MLIP）跑 plain-NEB（禁开 climbing，防便宜势拉崩协同路径），再逐像静态预算初始 `CHGCAR`（留备份防覆盖）后紧凑排版跑正式 CI-NEB；平坦/多峰或粗糙初态路径**严禁裸用 `IOPT=1`（LBFGS）默认 `LAUTOSCALE=T`**（遇负/近零曲率易周期性吹爆 `invcurv` 致锯齿空耗），默认改用 **`IOPT=7`（FIRE）**（或 `IOPT=3`），仅单峰凸势垒精修可用 `IOPT=1` 且显式加 `LAUTOSCALE=F, INVCURV=0.01, MAXMOVE=0.1`。
