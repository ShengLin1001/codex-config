---
trigger: model_decision
description: 本机 Windows 11 工具链（OVITO/PDF/hetbuilder/PotPlayer）、mcp-keeper 与浮屿常驻服务、代理、编码与脚本踩坑。
---
# Windows 本机环境、工具链与常见坑

## 软件与常驻服务
- **Python / PDF / 视频 / 浏览器**：
  - `hetbuilderpy` 锁定 `ase==3.22.1`（3.29 在 `get_bond_data` 崩溃）。
  - 本机无 LibreOffice；PDF 栅格化用 TeX Live 自带 `pdftoppm`（`D:\software\sci\texlive\2026\bin\windows\`，已在 PATH）。
  - 打开视频用 `D:\software\office\PotPlayer\PotPlayerMini64.exe`；在 agy 中给用户弹出图片/视频/本地 GUI 窗口须经 `windows-mcp`（`run_command` 跑在 `exebox-*` 隐藏桌面，直接 `Start-Process` 不会出现在 `WinSta0\Default` 屏幕上）。
  - 日常与 AI 驱动浏览器已定 Edge，不再推荐换浏览器。
  - 核验 `.ovito` session 用与本机 OVITO 同版本的 Python `ovito` 模块，不要起 OVITO Basic GUI 抢前台。
- **常驻服务**：
  - **MCP 与共享守护**（`playwright` 8931、`windows-mcp` 8932、`mobile-mcp` 8933，以及 `cua-driver` 命名管道守护）由 `D:\software\ai\mcp-keeper` 独立开机自启托管（不再由浮屿托管）；异常先查 `mcp-keeper` 日志、端口监听或 `cua-driver status`。
  - **浮屿**（`fuyu.exe`）常驻托管 `cc-connect`（`focusd.cc-connect`）、SSH 代理隧道与 SNTP 校时插件；隧道异常先看浮屿是否在跑。
- **无桌面自建工具双入口（2026-12-16）**：本机已清空桌面并日常使用 Flow Launcher，自建脚本/便携启动器一律不放桌面；终端短命令放 `C:\Users\louis\.local\bin\`（已在系统 `PATH`），图形/搜索快捷方式放 `%APPDATA%\Microsoft\Windows\Start Menu\Programs\自定义工具\`（新增 `.lnk` 未即时搜到时呼出 Flow Launcher 输 `reload`）。

## 网络、端口与代理
- **端口冲突排查**：本地服务遇端口绑定失败时，先查动态保留段 `netsh int ipv4 show excludedportrange protocol=tcp`。
- **Clash Verge 与 Tailscale**：`Script.js` 必须保留置顶 `PROCESS-NAME,tailscaled.exe,DIRECT`；`*.ts.net`/100.x 直连不走 7897（`curl --noproxy '*'`）；TUN 开启时 `nslookup` 校园 DNS 超时属 WFP 拦截，改用代理 curl 校内/学术域名验证；临时测试 `verge-mihomo` 测完必关（防主程序起不来内核断网）。

## 脚本、编码与链接坑
- **CRLF 编辑**：MSYS `sed -i` 与 `edit_file` 均会将 CRLF 文件静默转为 LF；CRLF 文件须用 Python `open(..., newline='')` 改；`python -I` 忽略 `PYTHONIOENCODING`，打印 emoji 需 `sys.stdout.reconfigure(encoding='utf-8')`。
- **PowerShell 5.1 / Python 3.10 / VBS**：含非 ASCII 的 `.ps1` 存 UTF-8 with BOM；`shell:startup` 下 `.vbs` 保持纯 ASCII。PS 5.1 禁拼含引号/正则/多行的 `python -c`（引号易被剥离报错），改用 `@'...'@ | & $py -` 单引号 here-string 管道或写会话 scratch `.py`；`pyforai` 为 Python 3.10，禁在 `f-string {...}` 内写反斜杠（先赋变量）。
- **SSH / 大文件**：脚本调 Windows `ssh.exe` 加 `-o BatchMode=yes -o LogLevel=ERROR`；非交互 `ssh zcm6` 先 `source ~/.bash_soft_env`；大文件截取用 Python 逐行查找，不用 GNU grep 大数量有界重复（防 OOM）；git-bash 取北京时间用 PowerShell `ConvertTimeBySystemTimeZoneId`。
- **目录链接**：普通用户建目录链接用 Junction（删时只删链接本身，绝不递归删）。
