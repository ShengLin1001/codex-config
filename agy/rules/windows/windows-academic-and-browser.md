---
trigger: model_decision
description: Windows 侧付费墙文献下载与归档标准、Edge CDP/Playwright 后台操作、WebView2 UIA 预热及 Elsevier 投稿系统坑。
---
# Windows 文献归档与浏览器/桌面自动化坑

## 文献下载与归档
- **付费墙全文**：调研结论依赖付费墙全文细节时，直接用 `p-literature-download` 批量下 PDF 并核验抽文本，不让用户手动下、不只凭摘要下结论。
- **“文献归档”三步完成标准**：1) `p-pdf2zotero` 入库到正确 collection（含星级/Extra）；2) `p-pdf-annotate` 标注并替换附件；3) 用户本人确认读过（不自行推断或提前建议勾掉 todo）。汇报按三步分列状态。

## Edge / Playwright / UIA 坑
- **Edge CDP 保留端口**（2026-10）：`start_edge.ps1` 报 CDP 无响应时多为 9333 落入 Windows 动态保留段，用 `netsh` 查段后改 `-port 9444`；bash 调本地接口加 `--noproxy '*'`。
- **后台标签页菜单**：Playwright 接管的非前台标签页 `hover`/`click` 易卡在 `visible and stable`，改用 `dispatchEvent(pointerdown)`、`el.click()` 或 `{force: true}`。
- **WebView2/Electron UIA 预热**：新版 Outlook 等首次 UIA 查询只返回外壳元素，等几秒重查即可，别急着退回截图坐标。
- **Elsevier 新投稿系统**（2026-10）：`submit.elsevier.com` 旧确认页报错时数据仍在服务端，可在已登录页通过 `auth.submit.elsevier.com` + `core.submit.elsevier.com/core/v1/submissions` 查回；扩展模式 `setInputFiles` 被拒时起本地 CORS+Private-Network HTTP 服务转 `DataTransfer` 赋值；审核页声明框只存在前端刷新即丢。
