---
name: p-handoff
description: "Use ONLY when the user explicitly asks to hand off, pack up, or carry the current session over to another agent or a later session. Do NOT invoke on your own for an ordinary summary of what was done. 触发：交接、handoff、给下一个 agent 写说明、把当前上下文打包。"
---

# 会话交接

根据用户指定的后续目标生成一份自包含、可继续执行的交接文档。

## 触发条件

只在用户显式调用时执行：Claude Code 输入 `/p-handoff`，Codex 写 `$p-handoff`。
普通的"总结一下刚才做了什么"不走本流程。

## 必备内容

- **顶部人话摘要（给用户看）**：正文最前面先用 5 行以内大白话交代当前推进到了哪一步、最关键的结论或代价、以及下一会话要接着干什么，不堆术语和脚本名；下方再写给下一个 agent 看的技术交接上下文。
- 当前目标、明确边界和已经确认的选择。
- 已完成工作及其验证证据；把事实、推断和未验证状态分开。
- 涉及的文件、关键位置、命令和当前 Git 状态。
- 尚未完成的事项、阻塞条件、风险和最小下一步。
- 下一会话建议显式调用的 skills。

优先引用已有的提交、diff、报告或规范，不复制其完整内容。删除无助于继续工作的对话过程，并遮蔽密钥、令牌、个人信息和敏感路径。

用户指定路径时写入该路径；否则写入操作系统临时目录，不污染当前仓库。完成后报告文件位置。
