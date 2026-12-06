# 其他远程计算集群速查

> 任一集群积累出独立流程或较多踩坑时，再单独拆成 `references/<cluster>.md`。

## `BSCC-A8`（并行云中卫，`a8s000114@BSCC-A8`）

- ParaCloud 网关不读 `~/.ssh/authorized_keys`，公钥必须在 **ParaApp 网页控制台**注册（`ssh-copy-id` 无效）。
- 从 `zcm6` 连 `BSCC-A8` 须走 `127.0.0.1:37897` 的 `HTTPS_PROXY` 隧道（已有 `~/.ssh/config` 勿动密钥）。
- 跨机传大目录用 `rsync -az --partial`，务必 `--exclude='CHG' --exclude='CHGCAR'`（VASP 算例里这两项通常占 80%+ 体积）。

## `nc-e`（并行云 `v5_192`，48 核，本科生 n2p2 教学/复现）

- 无外网直连、系统 git 仅 1.8.3（无 `switch`/`restore`/`-C`）。
- 往 `nc-e` 写文件前先与 PJ 确认目标路径，**勿碰**学生目录 `~/tutorial-au-n2p2-main`。

## `dghpc`（电光云浙江，`dg005238`）

- 平台生成的 RSA 密钥每 **30 天过期**，过期后需在「个人中心-SSH密钥管理」重置并替换 `~/.ssh/dghpc_dg005238`。
- 多台登录节点分属两套主机密钥，保留 `~/.ssh/config` 中的 `UpdateHostKeys no`（防轮流报 host key changed）。
