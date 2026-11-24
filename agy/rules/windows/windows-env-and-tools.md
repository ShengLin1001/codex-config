---
trigger: model_decision
description: 本机 Windows 10 硬件、工具链（Rust/OVITO/PDF/hetbuilder/PotPlayer）、浮屿常驻服务、代理端口、编码与脚本踩坑。
---
# Windows 本机环境、工具链与常见坑

## 硬件、软件与环境
- **GPU**：GTX 1050 Ti 4 GB（Pascal，无 bf16；2026-11 驱动 582.78 DCH），重任务需 CPU offload 且一次只跑一个。
- **Rust**：`D:\software\rust`（`CARGO_HOME=D:\software\rust\cargo`，`RUSTUP_HOME=D:\software\rust\rustup`，`source /d/software/rust/env.sh`）；16 GB 内存并发编译加 `CARGO_BUILD_JOBS=2`。
- **Python / PDF / 视频 / 浏览器**：
  - `hetbuilderpy` 锁定 `ase==3.22.1`（3.29 在 `get_bond_data` 崩溃）。
  - 本机无 LibreOffice；PDF 栅格化用 TeX Live 自带 `pdftoppm`（`D:\software\texlive\2026\bin\windows\`，已在 PATH）。
  - 打开视频用 `Start-Process 'D:\software\PotPlayer\PotPlayerMini64.exe' -ArgumentList '"<路径>"'`。
  - 日常与 AI 驱动浏览器已定 Edge，不再推荐换浏览器。
  - 核验 `.ovito` session 用同版本 Python `ovito` 模块（3.15.3），不要起 OVITO Basic GUI 抢前台。
- **浮屿托管**（2026-11）：`cc-connect`（`focusd.cc-connect`）、`playwright`/`windows-mcp`/`mobile-mcp`（`mcp-keeper`，端口 8931–8933，内存上限 2048 MB）及 SNTP 校时插件均由浮屿常驻；MCP 或隧道异常先看浮屿是否在跑。勿改本机太平洋时区。

## 网络、端口与代理
- **IPv6 回环 `::1` 被拦**（WSAEACCES 10013）：本地服务绑 `127.0.0.1` 不绑 `localhost`/`::1`，Node 程序加 `NODE_OPTIONS=--dns-result-order=ipv4first`。
- **本地服务端口**：选 `>15000`，避开 Hyper-V/WinNAT 动态保留段（`netsh int ipv4 show excludedportrange protocol=tcp`）。
- **Clash Verge 与 Tailscale**：`Script.js` 必须保留置顶 `PROCESS-NAME,tailscaled.exe,DIRECT`；`*.ts.net`/100.x 直连不走 7897（`curl --noproxy '*'`）；TUN 开启时 `nslookup` 校园 DNS 超时属 WFP 拦截，改用代理 curl 校内/学术域名验证；临时测试 `verge-mihomo` 测完必关（防主程序起不来内核断网）。

## 脚本、编码与链接坑
- **CRLF 编辑**：MSYS `sed -i` 会把整个 CRLF 文件转 LF；CRLF 文件用编辑工具或 Python `open(..., newline='')` 改；`python -I` 忽略 `PYTHONIOENCODING`，打印 emoji 需 `sys.stdout.reconfigure(encoding='utf-8')`。
- **PowerShell 5.1 / VBS**：含非 ASCII 的 `.ps1` 存 UTF-8 with BOM；`shell:startup` 下 `.vbs` 保持纯 ASCII。
- **SSH / 大文件**：脚本调 Windows `ssh.exe` 加 `-o BatchMode=yes -o LogLevel=ERROR`；非交互 `ssh zcm6` 先 `source ~/.bash_soft_env`；大文件截取用 Python 逐行查找，不用 GNU grep 大数量有界重复（防 OOM）；git-bash 取北京时间用 PowerShell `ConvertTimeBySystemTimeZoneId`。
- **目录链接 / npm**：普通用户建目录链接用 Junction（删时只删链接本身，绝不递归删）；npm 12 装 git 依赖设 `npm_config_allow_git=all`。
