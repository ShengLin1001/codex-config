---
name: p-edge-browser
description: "ALWAYS invoke BEFORE using Playwright browser MCP tools (browser_*). In Antigravity App / Codex App, prefer the app's built-in browser first; use this skill only when the built-in browser cannot do the job (needs page JS/API batch eval, blocked by upload sandbox, needs an existing tab/login in user's real Edge, or running in CLI/zcm6 without a built-in browser). Do NOT invoke for ordinary search, readable public pages, or routine browsing inside an app with a built-in browser. 触发：用我的 Edge / 日常浏览器打开、复用 Edge 登录态、页内 JS 批处理、内置浏览器传不了文件、WebFetch 403、Just a moment 验证页、过人机验证、CLI 或 zcm6 远程操作浏览器。"
---

# 真实 Edge 浏览器操作

## 何时用

按顺序升级，前一级够用就停：

1. **内置网页搜索**（如 WebSearch / `search_web`）：找信息、找链接。它返回的是搜索引擎的索引摘要，**不是页面原文**；需要准确数字 / 原文时要进页面核对。第三方供应商下 WebSearch 不可用（见 `ai-guide/reports/`），跳过本级直接用浏览器搜。
2. **内置网页抓取**（如 WebFetch / `curl`）：读公开静态页。
3. **桌面 App 内置浏览器**（Antigravity App `browser` 子代理 / Codex App `iab`）：在桌面 App 内，常规动态页浏览、点击、填表与日常操作默认优先走这一级，避免 Playwright Extension 挂载拖死 Gmail 等重型 SPA 或抢日常 Edge 焦点。
4. **本 skill（Playwright MCP 接管日常 Edge）**：仅在第 3 级做不到或不可用时升级——需要页内 JS / 私有 API 批处理、被内置上传沙箱拦截、需直接操作/复用日常 Edge 已开的页面或登录态，或处于无内置浏览器的 CLI（`agy` / Claude Code）与 `zcm6` 远程环境。

## 连接

- 工具是 Playwright MCP 浏览器工具（`browser_*`；Claude Code 为 `mcp__playwright__browser_*`，agy 经 `call_mcp_tool` 调 `playwright`），经 Playwright Extension 接管用户**日常 Edge**（带全部登录态），token 免确认。
- 在 zcm6 上：MCP 经 SSH 接管 Windows 上的 Edge，路径、取文件和排障都不同，先读 `references/remote-zcm6.md`，不跑 `check-conn.sh`。
- 连不上时先跑 `bash scripts/check-conn.sh`，它会直接告诉你是哪一类故障；它另起一个客户端，不影响当前会话的连接。
- MCP 配置 args 带 `--init-page <skill 目录>/scripts/agent-indicator.cjs` 时，接管的标签页有橙色呼吸边框，点击 / 悬停前光晕光标移到目标并高亮它（每个动作多约 0.5s）。看不到这些效果就查这条参数；脚本出错会被吞掉，不影响操作。
- 脚本没覆盖到的，查对应客户端的 MCP 配置（Claude Code：`~/.claude.json`；agy：`~/.gemini/config/mcp_config.json`）→ `mcpServers.playwright`：
  - 报 `Extension not found in ...Google\Chrome` → args 缺 `--browser msedge`。
  - 扩展页报 `Failed to connect to MCP relay: WebSocket error` → env 缺 `NODE_OPTIONS=--dns-result-order=ipv4first`（若遇 IPv6 回环被拦，relay 默认听 `[::1]`）。
  - 弹出选标签页界面 / token 不符 → 扩展状态页重新生成 token、重启 Edge，再从扩展 localStorage 读出写回配置（不在对话中显示 token）。
  - `agy` 经 `mcp-keeper`（HTTP `127.0.0.1:8931`）持续报 `session not found` 且 8931 在线 → 多因 Edge 扩展调试连接断开（点顶部横幅「取消」、关完接管标签组或网络瞬断）致服务端销毁 `session ID`，新开会话或重连 MCP 即可恢复（非 skill 规则自动关闭所致）。

## 操作规范

- 读内容用 `browser_evaluate` 取 `document.body.innerText` 的目标片段，不要整页 snapshot 灌进上下文；要点击 / 填表时再用 `browser_snapshot` 拿元素 ref。
- 自己新开的标签页用完关闭；不动用户原有标签页。
- 及时断开调试挂载：Playwright Extension 调试器挂在浏览器上（顶部横幅「已开始调试此浏览器」）会明显拖慢 Gmail 等重型 SPA。任务结束或改由用户自己在 Edge 操作时，关闭自己接管的全部标签页以自动断开调试；若需保留页面供用户继续操作，明确提醒用户点顶部横幅「取消」解绑（不会关标签页）。
- 点击、填表、下载可直接做；**提交不可撤回的内容**（投稿、付款、发送消息、删除）前先向用户确认。
- 文献下载优先用 `$p-literature-download`（批量、按 DOI、带重试）；本 skill 只处理零星单篇。
- `browser_run_code_unsafe` 的 `filename` 只能读 MCP 输出目录（`--output-dir`，本机是 `C:/Users/louis/.claude/playwright-output`）和工作目录里的文件。skill 自带的脚本先复制进输出目录，再传复制后的绝对路径，用完删掉副本。
- 上传本地文件：扩展模式下 `setInputFiles` 和 `browser_file_upload` 都可能无效。这时用 `scripts/make-upload-js.py` 在输出目录里生成内嵌文件的 JS，交给 `browser_run_code_unsafe` 的 `filename` 执行。
- 后台标签页交互：非前台标签页里的菜单或按钮用 `hover`/`click` 易卡在 `visible and stable`，改用 `dispatchEvent('pointerdown')`、`el.click()` 或 `{force: true}`。
- 常规操作禁止主动 `bringToFront()` 抢前台：非「交人接管」场景不得把 Edge 拉到前台打断用户；遇后台页被浏览器节流冻结（如 163 邮箱卡加载），优先复用浏览器 Cookie 在页内 `fetch` 发请求，确需切前台或换同站第二个已保存账号时先征询用户。

## 多会话并行

扩展（≥ 0.5.0）允许多个会话同时接管：每个会话的标签页在各自颜色的标签组里，互相看不到也抢不到。仍然共享的有：

- **登录态**：同一个 Edge profile、同一份 cookie。不要登出或切换账号，否则其他会话一起掉线。
- **站点访问量**：多个会话同时批量访问同一站点（如同一出版商下载文献）更容易触发人机验证或限流，改为一个会话做。
- **前台弹窗**：每次建立连接都会把 Edge 拉到前台一次——MCP 是靠启动 `msedge.exe` 打开连接页来连的，无法静默。会话关掉自己全部标签页后连接即断，再用会重连再弹，所以任务中途别把自己的标签页全关掉。

## 登录与注册

凭据留在用户侧（Edge 已停用自带密码保存/填充，统一由 Bitwarden 扩展 + Windows Hello 管理），Agent 只负责导航、填邮箱、读验证码与后续操作：

1. **已有账号登录**：先检查 Cookie 是否仍有效，有效就直接继续；过期或未登录时打开登录页，按下文「交人接管」请用户按 `Ctrl + Shift + Y` 经 Bitwarden 扩展（Windows Hello）填充登录，完成后再接手。遇到短信、扫码或二次验证同理交人；触发 Google 2FA / 通行密钥等安全验证弹窗前，须确认 Edge 主窗口未最小化（可放后台），否则弹窗会被节流卡在 `about:blank` 无法推送至手机。
2. **低敏感调研 / 试用站注册**（须经用户确认）：默认测试邮箱用 `peijun627728@gmail.com`；收验证码优先走无界面只读渠道（已装 Gmail 插件则直调；否则用浮屿凭据库对应的只读 IMAP 脚本 `F:\scratch\life_daily\email\read_island_mail.py` / `read_mail_body.py`，走 `BODY.PEEK` 不改已读状态），仅前两者不可用时才退回日常 Edge 读 Gmail 网页（读完即关标签页）。支持邮箱验证码免密登录时优先走免密；必须设密码时，填完邮箱与验证码后停在密码框交由用户用 Bitwarden 扩展生成并保存。
3. **凭据红线**：严禁将 `bw.exe` 与用户主 Bitwarden 库接入 Agent 自动调用；不读取、不导出明文密码，也不在对话、日志或报告中留存密码；涉及付费、绑卡、实名 KYC 或主力账号注册，一律由用户本人完成。

## 人机验证

先判状态再决定对策——两类验证的处理方式相反。取 `document.documentElement.outerHTML` 前 200k 转小写后匹配：

| 状态 | 判据 | 对策 |
|---|---|---|
| Cloudflare 质询 | `just a moment` / `cf-turnstile` / `cf_chl_opt` / `challenges.cloudflare.com` / `verifying you are human` / `request verification` / `enable javascript and cookies to continue` | 等 → 脚本点 → 交人 |
| 图形验证 | `hcaptcha` / `g-recaptcha` / `recaptcha/api` | 直接交人 |

**Cloudflare 质询**

1. `browser_wait_for`（`textGone: "Just a moment"`，或 `time: 10`）。多数 Turnstile 在日常 Edge 上自动放行，到此为止。
2. 仍在质询页：`browser_run_code_unsafe`，`filename` 传复制进输出目录的 `scripts/turnstile-click.js`（见「操作规范」，不必贴全文）。脚本拟人轨迹点复选框，内含 6s 等待并回报 `passed`。
3. `passed:false` 再跑一次，**最多两轮**；两轮不过按下面交人。

**交人接管**

图形验证码一律走这条，Cloudflare 两轮不过也走这条。用户多半没盯着终端，所以顺序是**先让他看见，再等**：

1. 把标签页弹到前台——`browser_run_code_unsafe`：
   ```js
   async (page) => { await page.bringToFront(); return page.url(); }
   ```
2. 响铃提醒（PowerShell，响在用户机器上）：`[console]::beep(880,300)`。
   别在 `browser_run_code_unsafe` 里往 stdout 写 `\a`——那是 MCP 的 JSON-RPC 流，会冲掉协议。
3. 告诉用户"请在已弹出的标签页完成验证"，然后每 5s 用 `browser_evaluate` 复判状态，放行后继续。

**不要刷新页面**——刷新重置质询并加重风控评分。

**陷阱**

- 绝不点 hCaptcha / reCAPTCHA 的复选框：点了会升级成图片题，比原地不动更糟。脚本只认 Turnstile。
- Cloudflare 主要按**出口 IP** 打分。本机 Edge 走系统代理（`127.0.0.1:7897`）时质询可能永远停在 in progress；这种情况脚本再点也没用，要么让用户临时关代理，要么交人。
- 过一次后 `cf_clearance` cookie 对该站点通常可用一段时间，后续访问别再主动触发质询。
- 任何情况下都不要反复刷新重试。

撞过的站点先查 `references/site-notes.md`，过完再把新情况追加一条。
