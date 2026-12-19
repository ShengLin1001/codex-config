---
trigger: model_decision
description: 文献检索与引用核验（CrossRef/OpenAlex）、付费墙下载与归档三步标准、跨机器邮箱协作及跨平台 Shell/JSON 陷阱。
---
# 学术文献与跨平台脚本通用边界

## 文献检索、下载与归档
- **找全文 PDF 先查本机 Zotero 库**：查找参考文献全文按「当前项目目录 → 本机 Zotero 活跃库（按 `prefs.js` 核对真实 `zotero.sqlite`/`storage/`，当前在 `F:\data\zotero\`）→ 联网检索/下载」顺序执行；未查 Zotero 不得声称本地缺失或重复下载。
- **DOI/引用必核验**：网页搜索返回的 DOI/引用编造率高，写入报告或下载前必须用 CrossRef API（`https://api.crossref.org/works/<DOI>` 或 `?query.bibliographic=<标题>`）核实存在且元数据匹配。
- **OpenAlex 限制**：匿名配额有限（先看 `X-RateLimit-Remaining`）；订阅刊摘要覆盖偏低，统计文献量时改用 `title.search` 作下限并配合 CrossRef 补充。
- **付费墙全文**：调研结论依赖付费墙全文细节时，直接用 `p-literature-download` 批量下 PDF 并核验抽文本，不让用户手动下、不只凭摘要下结论。
- **“文献归档”三步完成标准**：1) `p-pdf2zotero` 入库到正确 collection（含星级/Extra）；2) `p-pdf-annotate` 标注并替换附件；3) 用户本人确认读过（不自行推断或提前建议勾掉 todo）。汇报按三步分列状态。

## 跨机器邮箱与脚本通用坑
- **文件邮箱**：Windows → zcm6 放 `ai-guide/mailbox/to-zcm6/`，回信放 `to-win/`（原名加 `-ack` / `-reply`）；只执行明确写明“用户已批准”的任务。
- **Bash 循环 stdin**：`while read` 循环内调用 `srun` / `ssh` / `mpirun` 会读空 stdin 导致只跑第一条，必须把循环输入挪出 stdin（`read -u 9` / `9<<<` 且命令加 `</dev/null`）。
- **含反斜杠 JSON**：写含 Windows 路径的 JSON 配置用 Python `json.dump`，不用 shell heredoc。
