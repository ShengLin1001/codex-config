---
name: p-response-letter
description: "ALWAYS invoke BEFORE writing, rewriting, or polishing a journal Response Letter / Rebuttal for PJ, including revising individual reviewer answers or restructuring tone and layout. Do NOT invoke for ordinary manuscript drafting (use p-article-polishing) or code tasks. 触发：写 response letter、改审稿回复、大修回复信、润色审稿回复、回复审稿人意见、rebuttal 成文。"
---

# P Response Letter

给 PJ 撰写或修改期刊审稿回复信（Response Letter / Point-by-Point Rebuttal）时，**以自然、克制、独立自洽的顶刊实证风格为标准**（参照本组 *Acta Materialia* 2026 高扬老师审改终稿与 *Nature*/*Nat. Commun.* 公开同行评审语料），杜绝 AI 味与技术报告式流水账。

## 成文硬约束（反 AI 痕迹）

1. **单条回复完全独立自洽**：
   - **严禁跨审稿人互引**（绝不写 `see Response to Reviewer #X`、`详见对审稿人 X 的回复`）。每位审稿人通常只看自己的问题区，若多位审稿人问到相近问题，在各自回复中独立、简明地完整作答；若需展示同一张图，在各自回复下按全篇顺序独立重编号放图，不写“重复附上”。
   - **单问首次出现即定义符号/公式**：每条回复既然独立阅读，凡该问内用到的关键符号、缩写或判据公式（如 `FCC-HCP energy reversal ($\Delta E^{\mathrm{H-F}} = 0$)`、`Fermi level ($E_F$)`、`unstable stacking fault energy $\gamma_{\mathrm{usf}}$`），必须在该条回复**第一次提到对应概念时**附上定义，不可拖到后文才补写，也不得默认审稿人看过其他问题。
   - **允许且鼓励定位正文修改位置**（如 `(Section 3.2, Figs. 5 and 6)`、`(Page 11, Lines 423–425)`）；讨论正文已有图时，必要时可直接裁取或自由组合正文对应子图嵌入回复信，方便审稿人就地对照。
2. **说人话，禁造自创术语，不随意省略**：
   - 只使用目标稿 `manuscript.md`、本组前作已定义的术语，或领域公认词汇；优先直接复用审稿人原问中的关键词（如 `Lattice fitting`、`reconstructed local distributions`）。严禁自造生硬复合黑话或口语化比喻（如“原子桥”、“倒 V 型”、“peak at”、“linked to”）。
   - 宁可保留必要限定词与变量前缀（如 `critical lattice constant for the FCC-HCP energy reversal`、`Ag ($a_{\parallel,1} = 2.60\text{–}3.10\text{ \AA}$)`），也不要为省字省略变量名或在正文中滥用非正式 `vs.` 缩写。
3. **数据图引用位置、图序推进与括号克制**：
   - 展开描述数据图走势、曲线对比或机理示意图时，图引用优先放句首（`As shown in Fig. R1(e–h), ...` / `As illustrated in Fig. R13(b), ...`），不习惯性地把核心数据图挂在句尾括注 `(Fig. RX)`；**但仅指明补充图件/分量图的提供位置时，用自然介词短语放句末更顺畅**（如 `The corresponding normal and shear strain components (...) are provided for all four films in Fig. R2.`），切勿强行倒装。
   - 解读多面板组合图时，正文叙述须严格按照图面板编号顺序推进（如 `(a–c) → (d, e) → (f, g)`），不来回跳号指代。
   - 括号仅用于正文/SI 定位、简短符号定义或极简并列数值，严禁在括号内塞完整补充句或两层嵌套说明。
4. **紧扣原问，不跑题、不抖露内部黑盒**：
   - 审稿人问哪几个因素就直答哪几个，不自行发散或绕回未问及的因果；展示新方法或路径对比时，**先给已知基准态验证**，再给非平衡态新结果。
   - 不往回复正文堆砌审稿人未问到的内部流程与计算细枝末节（软件小版本号、未滤波/裁边比例、合成校验测试等）；只讲图中有直接证据的结论。
5. **图表精简，图优于表**：
   - 优先用干净清爽的图展示趋势与对比，少用密密麻麻的大表格罗列数据；审稿人未要求的内部验证/敏感性汇总图不硬塞进回复信。
   - 回复信插图严格遵守 `p-plot-figure` 去 AI 痕迹硬标准（无图底灰色小字、无网格、主刻度 ≤ 7、子图 title 不加粗且字号与坐标轴相近、无花哨箭头注释框或多余底色、清爽图例；复杂多面板一律 PPT 组图导出）。
6. **自然段推进 + 独立行红字下划线收尾句（本组 AM 范式）**：
   - 短/中回复直接用连贯自然段推进，避免套用 `1. **粗体短语标题（括弧摘要）。**` 清单腔；遇争议不卑不亢，直接给边界与定量证据，不用机械套话。
   - 开场总体感谢简洁自然，不机械复述审稿人每一句夸奖，也不在总信开头塞超长数字流水账。
   - 每条涉及改稿的回复结尾**另起一段**，用本组惯用句式收口并明确指出稿件/SI 修改位置，如 `To comply with your suggestion, we have revised Section X (Page Y, Lines Z)...`（审阅与 Word 交付版中该段统一用**红色加下划线**标示；正文尚未修改时只写章节与图号，严禁编造页码行号）。需要展示修订片段时紧随其后给出清晰蓝字引文块。
7. **双语同步、单轮标红与科学诚实**：
   - 同时维护英文主稿与中文审阅净稿时，严格保持 1:1 逐段同步；每轮修改先将上一轮红字清黑，**仅将本轮新改词句标红（`#D93025`）**。
   - 压缩篇幅与去黑话时守住证据边界，不扭曲数据或拔高动词强度；凡新增文献与因果论述须先实读 PDF 原文核验；不掺 `language.md` 模型腔词汇与高频长破折号（`—`）。

## 典型回复结构（供节奏参照）

- **简明确认/纠错类**（1–2 段）：首句直接认同并说明核心改动 → 另起一段红字下划线 `To comply with your suggestion, we have ...` 指出正文/SI 修改位置。
- **方法重算/模型解释类**（2–3 段 + 精简图）：首段直面问题并给核心结论 → 中段句首引图用平实物理语言说明新方法与关键发现（少堆参数细节）→ 另起一段红字下划线收口句定位正文/SI 修改位置。
- **争议定量讨论类**（3–4 段 + 1 图/简表）：首段承认合理边界并给出主判断 → 中段按“实验 → 模拟/理论 → 独立佐证”自然推进 → 另起一段红字下划线收口句落盘改稿位置。

## 交付前自检

- [ ] 全文零跨审稿人互引（无 `see Response to Reviewer` / `见审稿人 X`）；跨审稿人共用图均独立顺序重编号；每问首次出现的关键符号/判据公式均已就地定义。
- [ ] 全文说人话、无自造术语、无随意省略变量名/限定词；展开数据图优先句首 `As shown/illustrated in Fig. ...`（仅交代补充图位置可自然放句末）；多面板按图序展开不跳号。
- [ ] 无频繁括号夹带长解释或双层嵌套括号；紧扣原问，无未问及的内部细枝末节。
- [ ] 每条改稿收尾句均另起一段、采用 `To comply with your suggestion / comments, ...` 规范句式（标红加下划线）并准确定位改稿处。
- [ ] 插图均符合 `p-plot-figure`（无底注灰字、无网格、子图 title 不加粗且字号匹配轴字体、主刻度 ≤ 7）；无臃肿数据罗列大表。
- [ ] 审稿人原文逐字保留；中英文 1:1 同步且仅本轮新改标红；图/表编号全篇一致。
