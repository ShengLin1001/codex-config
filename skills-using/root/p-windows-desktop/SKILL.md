---
name: p-windows-desktop
description: "ALWAYS invoke BEFORE the first windows-mcp call that clicks, types, scrolls, presses keys, launches or switches apps, or takes a screenshot on PJ's Windows desktop, including a one-off click, screenshot, or demo. Do NOT drive or screenshot the desktop through windows-mcp without loading this skill first. Do NOT invoke when PowerShell, an API or p-edge-browser can do the job. 触发：操作桌面软件、截桌面图、点一下、在某个窗口里输入、打开或切换应用窗口、用 windows-mcp、演示 windows-mcp、接管电脑。"
---

# Windows 桌面操作（windows-mcp）

只在命令行 / API 和 `p-edge-browser` 都不够时才动桌面。核心顺序：**先只读侦察，确认框获批后才改变桌面**。

## 授权规则

- 需要接管的调用（relaxed 策略）：`Click`、`Type`、`Scroll`、`Move`、`Shortcut`、`MultiSelect`、`MultiEdit`，以及 `App` 的 `switch` / `resize`。`Screenshot`、`Snapshot`、`PowerShell`、`App launch`、`Process` 不需要接管——正因如此，不能拿它们在获批前改变桌面。`ControlStatus` 可查 `state` 和 `policy`（strict 策略下全部要接管）。
- 每段控制期的第一个需接管调用会先弹确认框（琥珀色边缘 + 10 秒倒计时），调用一直阻塞到有结果：点 Allow 或无人应答到倒计时结束 → 接管；点 Deny → `CONTROL_DENIED`；用户继续用电脑但不回答 → `USER_CONTROL`。
- 控制期没有时限：两次调用之间思考多久都不会自动交还，蓝色光晕一直亮、用户的鼠标键盘一直被拦，直到 `ControlStatus` 带 `release=true` 交还、用户接管或 server 退出。所以要提问用户或交付结果时，先 release，再回复；接下来较长时间不操作桌面（等程序跑完、跑长命令或子 agent）也先 release，回来再重新接管，代价只是再弹一次确认框。
- 许可持续到用户接管（大幅晃动鼠标或按 `Ctrl+Alt+Shift+Backspace`）为止，之后的调用会重新弹框。用户拒绝、无视确认框或从 AI 手里抢回桌面后，在他静止 10 秒之前，调用一律直接返回 `USER_CONTROL`，不再弹框。

## 截图规则（无头优先，有头先弹窗）

- **优先无头单窗截图**：只需查看单个位于当前虚拟桌面且未最小化的窗口（即使被前台窗口遮挡）时，先经 `windows-mcp` 的 `PowerShell` 工具调用 `D:\software\ai\agent-desktop\agent-desktop.exe`（不要走 `run_command`，后者在 `exebox-*` 隔离桌面下 `EnumWindows` 会失败）：
  1. `agent-desktop.exe list-windows` 查目标 `id`（`w-<hwnd>`）及 `minimized` 状态；
  2. `agent-desktop.exe screenshot --window-id <id> "<PNG路径>"` 无头抓图，不抢焦点、不受遮挡，再用 `read_file` 查看。
- **有头截图前必须桌面弹窗提醒**：目标窗口已最小化、在其他虚拟桌面（被 `DWMWA_CLOAKED` 屏蔽，`list-windows` 不可见），或需截取全屏 / 多窗口排布 / 顶部栏与桌面组件时，才改用 `windows-mcp` `Screenshot`。**在非控制期调用有头 `Screenshot` 前**，必须先经 `windows-mcp` `PowerShell` 跑置顶提醒弹窗：
  `powershell -NoProfile -ExecutionPolicy Bypass -File "<本 skill 目录>/scripts/screenshot-notice.ps1" -target "<要截什么画面>"`
  弹窗告知用户即将截图内容并请先别动（默认 15 秒倒计时自动继续，用户可点「立即截图」立刻关窗截屏，或点「取消」返回退出码 `1`）。返回 `0` 再调 `Screenshot`；返回 `1` 时中止截图并询问用户。已处于蓝光接管控制期时免弹。

## 流程

运行脚本：`powershell -NoProfile -ExecutionPolicy Bypass -File "<本 skill 目录>/scripts/desktop-state.ps1"`，输出前台窗口的 pid、标题、矩形，以及各窗口是否最小化。

1. **只读侦察**：跑脚本留底，确定目标窗口标题或要启动的程序；看画面按「截图规则」无头优先、有头先弹窗，不用 `Snapshot`。这一步不启动、不切换、不最小化、不点击。
2. **接管**：先用一句话告诉用户“即将接管，请别碰鼠标键盘；确认框点 Allow now 后立刻松手，或等倒计时”。然后第一个需接管调用就发 `Shortcut` `win+m`，获批后才最小化全部窗口。
3. **单独调出目标窗口**：已有窗口用 `App switch`，name 写完整窗口标题，它会把窗口从最小化还原并核验前台；新程序先 `App launch`，再 `App switch` 一次。
4. **核验**：再跑一次脚本，前台的 pid 和标题对上才继续，并记下矩形。之后所有坐标都要落在这个矩形里。
5. **操作**：核验过就连续下发，不必每步截图。`Type` 带 `loc` 时会先点击该点，把焦点拉回目标；`Shortcut` 会发给当前前台窗口，发之前要确认前台。弹出新窗口或对话框、或者任何调用报错后，回到第 4 步。
6. **收尾**：按 PID 关掉自己开的进程（自己开的 Notepad 用 `Stop-Process` 直接关，不会弹保存框）。用 PowerShell 跑 `(New-Object -ComObject Shell.Application).UndoMinimizeALL()` 还原窗口，它不需要接管，用户中途抢回桌面也能用。最后再跑一次脚本，和第 1 步的结果对照。还原后前台可能换成别的窗口：仍在控制期就用 `App switch` 切回第 1 步的前台窗口，否则告诉用户。最后调 `ControlStatus` 并传 `release=true`，返回 `state: ready`、光晕熄灭，才算收尾完成。

## 陷阱

- `USER_CONTROL`：用户正在用电脑，或者刚拒绝过。不要循环重试：先收尾还原桌面，再问用户。需要等待时用 PowerShell `Start-Sleep -Seconds <wait_seconds + 1>`，等到 `ControlStatus` 返回 `ready` 再试。
- `CONTROL_PREEMPTED` 且 `executed_steps: 0`：刚接管、光晕还没出来时用户动了鼠标，这一步什么都没执行。等用户静止后重试一次即可。
- 置顶窗口（如 Claude sessions 小窗）不受 `Win+M` 影响，可能盖住目标窗口的一部分，坐标要避开它。
- `App launch` 后新窗口显示在最上层，前台焦点却可能还在 explorer 上，这时 `Shortcut` 会发到桌面。
- `App(launch_executable)` 拉起 `powershell.exe`、`cmd.exe` 等控制台程序时不分配可见控制台窗口（`MainWindowHandle=0`），脚本内的 `Get-Credential` 或交互提示会静默卡在后台；需要用户可见的控制台或交互弹窗时，改用 `windows-mcp` 的 `PowerShell` 工具执行 `Start-Process` 启动，并用 `desktop-state.ps1` 核验目标窗口或对话框已出现在真实桌面。
- `Screenshot` 截图时会隐藏 AI 光晕和提示条，截不到不代表没接管。
- `Snapshot` 只在需要元素名称或 id 时用，而且要等第 4 步核验过、目标窗口单独在前台后再用，`region` 限定在目标矩形内。它读 UI Automation 时会让 VS Code 等 Electron 程序开启辅助功能、导出整棵元素树，曾在侦察阶段读到满屏的 VS Code，导致其主进程卡死、所有 VS Code 窗口未响应；其他窗口也会挤占它的元素名额。
- WebView2 应用（如新版 Outlook）第一次读 UI Automation 只能拿到外壳，几秒后再读。
- `agent-desktop.exe` 在 Windows 上仅能操作/截取当前虚拟桌面且未最小化的窗口（跨虚拟桌面窗口处于 `DWM_CLOAKED` 状态不可见）；涉及 `click` / `set-value` / `scroll` 等纯 UIA 后台语义操作时可作 `windows-mcp` 的无头补充，需要 `--headed` 物理输入时仍走 `windows-mcp` 接管流程。
- 演示和试验只在自己新开的窗口里做，不要在用户已打开的文件上试。
