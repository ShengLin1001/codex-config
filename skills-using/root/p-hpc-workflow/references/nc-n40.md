# `nc-n40` 专有环境与红线（宁夏超算云 RTX 4090 GPU）

## 存储与软件红线

- **家目录配额仅 1 GB**（`/HOME/scw6f2o`）：严禁在 `~` 放软件、环境或数据。
- 工作与软件一律放 `~/run`（软链至 `/data/run01/scw6f2o`，默认配额 300 GB）或高速盘 `~/ssd`（`/ssd/home/scw6f2o`）；系统已将 `~/.conda`、`~/.cache`、`~/.local` 软链至 `~/run/...`。
- conda 环境内 `pip install` 严禁加 `--user`（防包路径冲突）。

## 网络边界

- 登录节点 `ln01`（32 核 256 GB，可编辑/下载/编译，**禁跑计算作业**）可直连外网。
- **计算节点不能联网**：所有 Python 包、源码、数据集与预训练模型权重须在 `ln01` 提前下载备齐后再提交作业。

## 调度、配比与监控

- **硬件与配比**：`gpu`（默认队列）与 `gpu_4090` 均为 NVIDIA RTX 4090（24 GB 显存，每节点 8 卡），固定配比 **1 GPU : 6 CPU 物理核 : 60 GB 内存**，**不支持超核**（`nproc × nthreads ≤ 6 × 卡数`），GPU 分区禁纯 CPU 作业。按秒计费（排队 `PD` 不计费）。
- **单机提交**：`sbatch -p gpu_4090 --gpus=1 ./run.sh`（首行 `#!/bin/bash` 即可，无固定模板；若复用 `pei_slurm_univ_submit.py` 需先扩充对应 preset）。
- **跨节点多机**：`sbatch -N <M> -p gpu_4090 --gres=gpu:8 --qos=gpugpu ./run.sh`（多机不用 `--gpus`），跨机 NCCL 须设：
  ```bash
  export NCCL_IB_DISABLE=0
  export NCCL_IB_HCA=mlx5_bond_0
  export NCCL_SOCKET_IFNAME=bond0
  export NCCL_IB_GID_INDEX=3
  ```
- **严禁 `salloc`**：程序跑完或断网不会自动释放，会空烧卡时；测试与生产一律走 `sbatch`。
- **监控与 IO 加速**：实时查作业与每卡 GPU 利用率用 `parajobs`；小文件集可无压缩 `tar -cf` 打包，作业启动时解到 `/dev/shm`（单卡 ≤60 GB、8 卡 ≤400 GB）。
