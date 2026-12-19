---
trigger: model_decision
description: 分析、排查本机 Windows 11 的 CPU、内存、GPU、显存、提交内存（Commit）、风扇噪音或进程占用与卡顿时读。
---
# Windows 本机性能与资源排查口径

## 1. 进程与整机内存（禁 `WorkingSet64` 累加）
- **同口径统计**：进程级一律以 **`WorkingSetPrivate`（任务管理器「内存」列同口径）+ `Commit`（PrivateBytes / `PagedMemorySize64`）** 采样并按进程名聚合；**严禁**对 Chromium / Electron / WebView2 等多进程应用直接累加 `Get-Process` 的 `WorkingSet64`（会把 `msedge.dll` 等共享库重复计入多倍）。
- **整机内存与 Commit**：同时汇报物理内存（已用 / 可用 / 总量）与系统 Commit（已提交 / 上限 = 物理内存 + 分页文件），并核实 `AutomaticManagedPagefile` 是否开启及分页文件实际写入量，避免把接近软上限误判为即将 OOM。

## 2. GPU 与核显 UMA 显存（禁单凭 `Shared Usage` 定罪）
- **成对采集**：同时采集 **`GPU Adapter Memory`（整机 Dedicated / Shared）** 与进程级 **`Total Committed` / `Dedicated Usage` / `Shared Usage`**；严禁单凭 `Shared Usage` 判定显存泄漏或归因系统 Commit。
- **已知记账特征**：
  - MyDockFinder（`Dock_64.exe`）等桌面合成/动效进程在窗口最小化与预览缓存下的账面 `Shared Usage` 可达数 GB，而真实 `Total Committed` 往往仅数十 MB；判断真实负担与泄漏必须盯 `Total Committed` 随时间的净增量。
  - 核显 UMA 跑 Vulkan 本地推理（如 Ollama）时，`ollama ps` 自报显存约只有实际系统物理内存增量的一半（权重与映射开销约 ~2×）。

## 3. CPU 与持续高负载排查
- **双口径 + 连续采样**：按**整机占比（`CPU% / 逻辑核数`）**与**单核占比**同时呈现，至少连续采样 2–3 次（间隔 3–5 s）排除瞬态毛刺。
- **单核持续空转**：优先排查高频轮询渲染（如 Rainmeter 带秒针/模糊皮肤）与崩溃残留的 CEF / 浏览器孤儿子进程（需按 PID 定位父进程与命令行）。

## 4. 本地 AI 与虚拟化默认兜底核查
- 排查本机资源或整体内存占用时，默认顺查一眼本地模型服务（Ollama `127.0.0.1:11434` / `ollama ps`，空闲卸载后不会出现在 Top 进程中）、WSL / VMware 虚拟机进程及 NPU 占用，避免漏报或误归因。

## 5. 历史卡顿与峰值回溯（优先 Argus MCP）
- 本机已常驻 Argus（`C:\Program Files\Argus\argus.exe`）并接入只读 MCP 服务器 `argus`；排查偶发卡顿、风扇起飞或短时高负载时，优先调用 `argus` 的 `get_overview`、`list_processes`、`find_history_events`、`get_history_moment`、`get_history_series` 回溯历史曲线与瞬间进程，再结合上述同口径指标深挖。
- **本地风扇哨兵与 `deja-vu` 写盘核查（2026-12-12 起）**：持续风扇高噪或内核态 CPU（`cpuKernel`）异常飙升时，先查看本地 1 分钟哨兵 `FanNoiseWatchdog` 落盘报告（`~/.cache/sys-ops/fan-alerts/`，由 `f:\scratch\sys_ops\scripts\fan_noise_watchdog.py` 产出）并核查 `deja-vu` 是否存在高频写盘自激（`~/.config/deja/policy.json` 保持 `auto_index: false`，由 30 分钟计划任务 `DejaPeriodicIndex` 离线刷盘；`~/.config/deja/exclude` 保持排除 `harness:opencode`）。
- **本机常见非故障功耗与 IO 画像（2026-12-16 / 2026-12-19 更新）**：(1) CPU 与核显共用 SoC 封装功耗预算（哨兵线 18 W），后台挂 `rustdesk.exe` 远控（~9% GPU 解码）叠 `Antigravity.exe` 核显合成或暴露 `wallpaper64.exe` 时，即使 CPU 仅 ~11–13% 也可顶破 18–24 W；未开 RustDesk 时，单独 `Antigravity.exe` 持续高频流式渲染连带 `dwm.exe` 也可持续托在 15–22 W 并顶破 18 W 哨兵线；(2) 联想电脑管家 `LAVService.exe` 在冷启动重型程序（`ChatGPT.exe`/`codex.exe`/`POWERPNT.EXE` 等）时会同步抢读 0.5–1.5 GB 推高内核态与功耗尖峰，排查短时内核态/IO 毛刺时优先与 `deja` 刷盘区分。
