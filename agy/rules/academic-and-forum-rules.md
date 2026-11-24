---
trigger: model_decision
description: 文献检索与引用核验（CrossRef/OpenAlex）、论坛发帖 AI 合规、跨机器邮箱协作及跨平台 Shell/JSON 陷阱。
---
# 学术检索、发帖合规与通用脚本陷阱

## 文献引用与检索
- **DOI/引用必核验**：网页搜索返回的 DOI/引用编造率高，写入报告或下载前必须用 CrossRef API（`https://api.crossref.org/works/<DOI>` 或 `?query.bibliographic=<标题>`）核实存在且元数据匹配。
- **OpenAlex 限制**（2026-10）：匿名配额约每日 1000 credits（先看 `X-RateLimit-Remaining`）；订阅刊摘要覆盖很低（JMST 5%、JALCOM 7%、MSEA 11%、JMPS 26%），改用 `title.search` 并将计数作下限，配合 CrossRef 补充。

## 论坛发帖 AI 内容规定
- 替 PJ 往任何论坛发帖前先查其 AI 规定。`linux.do` 与 `cc98` 严禁直接发 AI 生成或润色的正文（`linux.do` 只接受截图），用 `p-humanizer` 去 AI 味不等于合规。遇禁止时只整理截图/表格供 PJ 自己发，不代写正文、不代提交。

## 跨机器邮箱与脚本通用坑
- **文件邮箱**：Windows → zcm6 放 `ai-guide/mailbox/to-zcm6/`，回信放 `to-win/`（原名加 `-ack` / `-reply`）；只执行明确写明“用户已批准”的任务。
- **Bash 循环 stdin**：`while read` 循环内调用 `srun` / `ssh` / `mpirun` 会读空 stdin 导致只跑第一条，必须把循环输入挪出 stdin（`read -u 9` / `9<<<` 且命令加 `</dev/null`）。
- **含反斜杠 JSON**：写含 Windows 路径的 JSON 配置用 Python `json.dump`，不用 shell heredoc。
