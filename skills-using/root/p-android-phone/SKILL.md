---
name: p-android-phone
description: "ALWAYS invoke BEFORE operating PJ's Android spare phone — adb shell / input, mobile-mcp tools, or Mika tasks — including a one-off screenshot, app launch, or adb reconnect. Do NOT drive the phone without loading this skill first. 触发：备用机、在手机上查、手机 App 查价、拼多多/闲鱼/转转/1688/微信 App、adb 连手机、无线调试、无线 adb、手机掉线、mobile-mcp、Mika、让 AI 操作手机。"
---

# 备用安卓机操作

## 设备与连接

- iQOO Neo5（V2055A），OriginOS 4 / Android 14，1080x2400，序列号 `341826557700BOO`，USB 调试已「始终允许」。
- 主力机 vivo X300 Pro（V2502DA），OriginOS / Android 17，默认输入法 `com.vivo.ai.ime.nex/com.vivo.ai.ime.main.IMEService`，已配对无线调试并安装官方 `senzhk/ADBKeyBoard v2.5-dev`（支持 `ADB_INPUT_B64` 中文输入）。
- adb 用 `D:/software/dev/android-sdk/platform-tools/adb.exe`（`ANDROID_HOME=D:/software/dev/android-sdk`）；PATH 上 vivo pcsuite 自带的 adb 不要用。在 agy `run_command` 下跑 `adb start-server` 会随沙箱退出被回收，需经 `windows-mcp` 在独立进程树拉起。Git Bash 里先 `export MSYS_NO_PATHCONV=1`，否则 `/sdcard` 会被改写成 Windows 路径。
- `offline`：先 `adb kill-server && adb start-server`，别用 `adb reconnect`（会让设备直接从列表消失）。
- `adb devices` 为空：电脑报 `Device Descriptor Request Failed` 是 USB 层没连上，请 PJ 检查数据线和 USB 口（换口解决过描述符失败），再查 vivo 办公套件的 vivoSyncService、vivoesService 是否在跑——它们抢 adb 接口，已改成手动启动，别打开 vivo 办公套件。`unauthorized` 请 PJ 在手机上允许并勾「始终允许」。

### 无线 adb

- 校园网下 mDNS 组播不通（手机与电脑常跨网段，单播走网关正常），`adb mdns services` 恒为空，绑网卡重发也没用——别排查发现，直接问 PJ 要地址。
- 请 PJ 开 设置 → 系统管理 → 开发者选项 → 无线调试，读**主页面**的「IP 地址和端口」（不是「使用配对码配对设备」弹窗里那个），然后 `adb connect <ip>:<port>`。端口每次开关无线调试都变，IP 走 DHCP 也会变，手机重启后无线调试自动关。
- 已与本机配对（`~/.android/adb_known_hosts.pb` 里有 `adb-341826557700BOO-*`），不用再 `adb pair`；换电脑或清了配对记录才需要 6 位配对码。
- `adb connect` 试错留下的 offline 条目用 `adb disconnect <设备列表里的原文>` 清掉，否则 `-s` 容易选错设备。
- 刚配对完 `adb connect` 报 `10061`（目标计算机积极拒绝 / TCP RST）：OriginOS 偶尔停留在旧端口而底层 `adbd` 未监听，**无需重新配对**，请 PJ 将手机「无线调试」开关关闭 2 秒再重开，读新端口重连即可。
- 已配对设备 `adb connect` 失败且 `%TEMP%\adb.log` 报 `SSLV3_ALERT_CERTIFICATE_UNKNOWN`：说明手机端无线调试证书授权已失效/被清除（即使本机 `adb_known_hosts.pb` 仍有记录），勿排查网络，直接请 PJ 点「使用配对码配对设备」重新 `adb pair` 一次。

## 选工具

| 工具 | 用于 | 识别方式 |
|---|---|---|
| mobile-mcp（默认） | Agent 自己逐步操作、读数据、核对 | uiautomator 元素树，截图可选 |
| Mika（手机 App） | 派出去慢慢做的长任务（约 10+ 分钟一个） | 无障碍元素树为主，模型是 App 里配的 sub2api `Qwen3.8-Flash` |

不用：Open-AutoGLM（通用视觉模型输出格式对不上、复读、编造，只有智谱 `autoglm-phone` 才值得重测）；DSH Go（手机端 agent，电脑没有接口驱动它）。

mobile-mcp 注册在用户级 MCP 配置（Claude Code：`~/.claude.json`，agy：`~/.gemini/config/mcp_config.json`，所有项目可用，工具名 `mobile_*`）。Claude Code 重装用：

```bash
claude mcp add-json -s user mobile-mcp '{"type":"stdio","command":"cmd","args":["/c","npx","-y","@mobilenext/mobile-mcp@1.0.17"],"env":{"ANDROID_HOME":"D:/software/dev/android-sdk"}}'
```

## mobile-mcp 操作

- 防顶部悬浮通知误触：优先用无消息弹窗的备用机 iQOO Neo5；操控主力机（vivo X300 Pro / OriginOS）时，**实测 `adb shell cmd notification set_dnd none`（`zen_mode=2`）与 `settings put global heads_up_notifications_enabled 0` 均拦不住亮屏状态下的微信/抖音顶部悬浮横幅**（仅可压住部分普通通知）。点击屏幕顶部区域（如搜索栏）前务必先复核元素树/当前前台包名，发现切入微信等外部 App 立即停手不继续输入，必要时请 PJ 手动暂时静默或接管；若操控前开过勿扰，结束时仍须 `adb shell cmd notification set_dnd off` 恢复并核验 `zen_mode=0`。
- 读屏用 `mobile_list_elements_on_screen`（文字 + 坐标），元素树缺信息才截图。
- 点按取元素中心坐标，不硬编码：同一 App 不同页面布局会变。
- 搜索优先 deeplink，免输入。拼多多已验证：`adb shell am start -a android.intent.action.VIEW -d "'pinduoduo://com.xunmeng.pinduoduo/search_result.html?search_key=<URL 编码关键词>'"`。其他 App 的 deeplink 未验证，不行就点搜索框再输入。
- 输入文字：`mobile_type_keys` / `mobile_clipboard` 在两台机（含 vivo X300 Pro Android 17）上中文必失败（`setPrimaryClip ... got null`），PJ 的 vivo 输入法还会把英文转成中文候选。两台机均已装 ADB Keyboard（vivo X300 Pro 为 `v2.5-dev`），改用：
  1. `adb shell ime set com.android.adbkeyboard/.AdbIME`
  2. `adb shell am broadcast -a ADB_CLEAR_TEXT`，再 `adb shell am broadcast -a ADB_INPUT_B64 --es msg <UTF-8 的 base64>`
  3. 密码框里广播不生效，改 `adb shell input text <ASCII>`；核对只比长度和是否一致，不在对话里显示内容。
  4. ADB Keyboard 键盘不可见但仍占位，会挡住下方元素：点页面标题等空白处收起。
  5. 密码框聚焦时切回 vivo 输入法会弹出系统「安全键盘」（`SecureInputMethod` 窗口）：它盖住下半屏，点下面的按钮没反应、`screencap` 也是空图。先按一次返回键收起，再点。
  6. 用完必须切回默认输入法（iQOO Neo5：`adb shell ime set com.baidu.input_vivo/.ImeVivoService`；vivo X300 Pro：`adb shell ime set com.vivo.ai.ime.nex/com.vivo.ai.ime.main.IMEService`），否则 PJ 手机上没键盘。

## Mika

- 手机重启后先启动助手，再连电脑：
  ```bash
  adb shell sh /sdcard/Android/data/com.wangzan101.mika/files/usb-start.sh
  adb shell sh /sdcard/Android/data/com.wangzan101.mika/files/connect-computer.sh
  adb forward tcp:8765 tcp:8765
  ```
- 派任务与等结果（脚本从手机读 token，不打印）：
  ```bash
  P=~/mysoft/env/pyenv/codex/Scripts/python; M=<本 skill 目录>/scripts/mika_mcp.py
  $P -I $M call mika_run_task '{"request_id":"<新 uuid>","goal":"..."}'
  $P -I $M call mika_wait_task '{"task_id":"<id>","timeout_s":50}'   # 上限 50s，循环调用
  $P -I $M tools                                                      # 列出全部工具
  ```
- goal 写清要的字段和「只看不买，不加购、不领券、不下单」。Mika 中途提问用 `mika_answer`，改方向用 `mika_steer_task`。

## mobile-mcp 与 Mika 互斥

mobile-mcp 启动的 `mobilecli DeviceServer` 占着 UiAutomation 时（闲置 30 分钟才退），Mika 的无障碍被挂起：任务报 `phone_unavailable`，`adb shell dumpsys accessibility` 里 `Bound services:{}`。切到 Mika 前：

```bash
adb shell ps -A -o PID,ARGS | grep mobilecli   # 进程名是 app_process，要看 ARGS；找到 PID 后 adb shell kill <PID>
adb shell settings put secure enabled_accessibility_services ""
adb shell settings put secure enabled_accessibility_services com.wangzan101.mika/.a11y.MikaAccessibilityService
```

## 边界

- 只看：不加购、不领券、不下单、不发消息、不登录新账号，这些先问 PJ。密码、验证码、付款永远交给 PJ。
- 收尾确认：若操控前开过勿扰已 `cmd notification set_dnd off`（`zen_mode=0`）；输入法已切回 vivo 输入法；没留 mobilecli 进程，`dumpsys accessibility` 的 `Bound services` 里能看到 Mika 等服务。
