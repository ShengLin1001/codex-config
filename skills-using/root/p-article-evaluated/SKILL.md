---
name: p-article-evaluated
description: "Use when diagnosing or reviewing an academic manuscript's argument, structure, or language before submission. Diagnoses only — NEVER rewrites; rewriting goes to p-article-polishing. Do NOT invoke for code review, or for a polishing request. 触发：审稿前自检、评估这篇论文、看看论证站不站得住、只评不改、Not assessable。"
---

# P Article Evaluated

审稿前独立诊断：先验论证逻辑与结构，再逐遍扫语言。**只诊断、不改写全文**；改写交给 `p-article-polishing`。目标期刊体例与作者约定高于默认规范；标准与骨架见 [references/criteria.md](references/criteria.md)。

## 边界与路由

- 可评整稿、章节、图注或回复片段；声明实际读取范围，缺失材料导致不可判的维度标 `Not assessable`。
- 区分“报告缺失”与“研究未做”；不虚构数据或文献，不拿个人同义偏好覆盖全文已统一术语。
- **点名维度**：仅输出对应项，其余省略不占位；**指定 outline**：仅在明确提供时对照。
- **洁净稿件克制**：若论证闭环、表达准确克制且无硬伤，直接判 `Strong` / 未发现实质问题，**严禁凑条数或强改好句**。

## 四步诊断流程

1. **事实表**：提取主结论、空白类型（报道/知识/机理/实验/测量）、证据落点与比较口径。无法复述主结论即记结构问题。
2. **结构、图表与符号**：
   - 做分段 reverse outline（`位置 | 功能 | 推进结论/证据`），核对单向推进、无重复/回头路及 Abstract/Results/Discussion/Conclusion 等强口径。
   - 核对图表首次描述、Discussion 解释与图注（首句功能→逐 panel→图素，机理不进图注）；核对符号/缩写是否首现即定义（禁跨审稿人互引或因常见跳过）。
3. **逻辑漏洞与证据强度**：
   - 查主谓物理错配、因果混杂、替代解释未区分、比较维度跨量级/标量对曲线混比、个例扩普适及引言/结论超范围断言。
   - 按 `criteria.md` 核查动词与限定词，每条实质问题给可验证 `resolution test`。
4. **5 遍独立语言扫描**（严禁混扫）：
   ① `Grammar`；② `Idiomaticity`；③ `Clarity`（裸 `This/It`、比较对象、Given→New、嵌套长难句）；④ `Consistency`；⑤ `Preference only`（模型腔或等价写法，仅标“待作者复核”，不作硬错）。

## 问题记录、Fix Route 与交付

- **去机械标签、紧扣锚点**：诊断条目**不加机械 `Severity` 标签**，同根因合并一条列全位置；每条精炼写出「位置 / 证据锚点 → 问题诊断与 `resolution test` → `Fix route`」。
- `Fix route` 分流：文本/结构问题 → `p-article-polishing` 具体条款或 `直接改`（不引 `criteria.md`）；科学缺口 → `补实验 / 补计算 / 补分析 / 补引用 / 作者科学决策`。
- 交付清单（点名维度时省略无关项，无问题写 `未发现`）：1.评价范围与事实摘要 → 2.总体判断 → 3.维度评级（8 维 `Strong/Needs work/Critical/Not assessable`）→ 4.已确认问题（含证据锚点与 `Fix route`）→ 5.图表/符号/Outline 表 → 6.语言账本 → 7.值得保留与修改顺序。
