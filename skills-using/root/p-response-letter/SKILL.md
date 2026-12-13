---
name: p-response-letter
description: "ALWAYS invoke BEFORE writing, rewriting, or polishing a journal Response Letter / Rebuttal for PJ, including revising individual reviewer answers or restructuring tone and layout. Do NOT invoke for ordinary manuscript drafting (use p-article-polishing) or code tasks. 触发：写 response letter、改审稿回复、大修回复信、润色审稿回复、回复审稿人意见、rebuttal 成文。"
---

# P Response Letter

给 PJ 撰写或修改期刊审稿回复信（Response Letter / Point-by-Point Rebuttal）时，**以自然、克制、独立自洽的顶刊实证风格为标准**（参照本组 *Acta Materialia* 2026 高扬老师审改终稿与 *Nature*/*Nat. Commun.* 公开同行评审语料），杜绝 AI 味与技术报告式流水账。

## 成文硬约束（反 AI 痕迹）

1. **单条回复完全独立自洽**：
   - **严禁跨审稿人互引**（绝不写 `see Response to Reviewer #X`、`详见对审稿人 X 的回复`）。每位审稿人通常只看自己的问题区，若多位审稿人问到相近问题，在各自回复中独立、简明地完整作答。
   - **允许且鼓励定位正文修改位置**（如 `(Section 3.2, Figs. 5–6)`、`(Page 11, Lines 423–425)`），帮助审稿人核对改稿。
2. **克制括号，禁止括号夹带解释**：
   - 括号仅用于正文/SI 定位、简短符号定义或极简并列数值。
   - **严禁**频繁在括号内塞完整补充句或两层嵌套说明；有价值的内容拆成简洁自然句，无关细枝末节直接删去。
3. **紧扣原问，不跑题、不自嗨**：
   - 审稿人问哪两个因素（如“有限温度与缺陷”）就直答这两个因素，不自行发散到未问及的维度。
   - 不沉浸在内部计算细节中：不往回复正文堆砌软件小版本号、电荷溢出阈值、代码合成校验测试、无关归一化比值等审稿人未问到的细枝末节；不用“倒 V 型”等口语比喻，改用 `non-monotonic`、`peaks at equilibrium` 等规范学术表述。
4. **图表精简，图优于表**：
   - 优先用干净清爽的图展示趋势与对比，少用密密麻麻的大表格罗列数据。
   - 审稿人未要求的内部验证/敏感性汇总图不硬塞进回复信。
   - 回复信插图严格遵守 `p-plot-figure` 去 AI 痕迹硬标准（无图底灰色小字、无网格、主刻度 ≤ 7、无花哨箭头注释框或多余底色、短标题、清爽图例；复杂多面板优先 PPT 组图导出）。
5. **自然段推进 + 规范收尾句（本组 AM 范式）**：
   - 短/中回复直接用连贯自然段推进，避免套用 `1. **粗体短语标题（括弧摘要）。**` 清单腔。
   - 开场总体感谢简洁自然，不机械复述审稿人每一句夸奖，也不在总信开头塞超长数字流水账。
   - 每条涉及改稿的回复结尾统一用本组惯用句式收口并直接指出稿件/SI 修改位置，如 `To comply with your suggestion, we have revised Section X (Page Y, Lines Z)...` 或 `To address your concern, we have added ...`；无需额外写“摘要第 X 句拟修订如下”这类自我解说，需要展示修订片段时直接给出清晰引文块。
6. **守住科学诚实与证据边界**：
   - 压缩篇幅与去技术黑话时，不扭曲数据、不夸大结论确定度（有独立验证才用 `confirm`，未补算的支路坦诚说明边界）。
   - 不掺模型腔词汇与高频长破折号（`—`）插入语，优先使用逗号与短句。

## 典型回复结构（供节奏参照）

- **简明确认/纠错类**（1–2 段）：首句直接认同并说明核心改动 → 末句 `To comply with your suggestion, we have ...` 指出正文/SI 修改位置。
- **方法重算/模型解释类**（2–3 段 + 精简图）：首段直面问题并给核心结论 → 中段用物理语言说明新方法与关键发现（少堆参数细节）→ 末句 `To comply with your suggestion, we have ...` 落到正文/SI 修改位置。
- **争议定量讨论类**（3–4 段 + 1 图/简表）：首段承认合理边界并给出主判断 → 中段按“实验 → 模拟/理论 → 独立佐证”自然推进 → 末句落盘改稿位置。

## 交付前自检

- [ ] 全文零跨审稿人互引（无 `see Response to Reviewer` / `见审稿人 X`）。
- [ ] 无频繁括号夹带长解释或双层嵌套括号；括号仅用于定位或极简符号/数值。
- [ ] 每条回复紧扣审稿人原问，无跑题发散、无未问及的内部验证细枝末节、无口语化比喻。
- [ ] 收尾句统一采用 `To comply with your suggestion / comments, ...` 或等价规范句式并明确定位改稿处。
- [ ] 插图均无底注灰字、无网格、无花哨箭头框、主刻度 ≤ 7；无臃肿数据罗列大表。
- [ ] 审稿人原文逐字保留；改稿定位与图/表编号全篇一致。
