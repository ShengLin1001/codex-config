---
name: p-response-letter
description: "ALWAYS invoke BEFORE writing, rewriting, or polishing a journal Response Letter / Rebuttal for PJ, including revising individual reviewer answers or restructuring tone and layout. Do NOT invoke for ordinary manuscript drafting (use p-article-polishing) or code tasks. 触发：写 response letter、改审稿回复、大修回复信、润色审稿回复、回复审稿人意见、rebuttal 成文。"
---

# P Response Letter

给 PJ 撰写或修改期刊审稿回复信（Response Letter / Point-by-Point Rebuttal）时，**以自然、克制、独立自洽的顶刊实证风格为标准**（参照本组 *Acta Materialia* 2026 高扬老师审改终稿与 *Nature*/*Nat. Commun.* 公开同行评审语料），杜绝 AI 味与技术报告式流水账。

## 成文硬约束（反 AI 痕迹）

1. **单条回复完全独立自洽**：
   - **严禁跨审稿人互引**（绝不写 `see Response to Reviewer #X`、`详见对审稿人 X 的回复`）。每位审稿人通常只看自己的问题区，若多位审稿人问到相近问题，在各自回复中独立、简明地完整作答；若需展示同一张图，在各自回复下按全篇顺序独立重编号放图，不写“重复附上”。
   - **单问首次出现即定义符号/公式**：每条回复既然独立阅读，凡该问内用到的关键符号、缩写或判据公式（如相变能差、费米能级、层错能符号等），必须在该条回复**第一次提到对应概念时**附上定义，不可拖到后文才补写，也不得默认审稿人看过其他问题。
   - **允许且鼓励定位正文修改位置**（如 `(Section 3.2, Figs. 5 and 6)`、`(Page 11, Lines 423–425)`）；讨论正文已有图时，必要时可直接裁取或自由组合正文对应子图嵌入回复信，方便审稿人就地对照。
2. **说人话，禁造自创术语，不随意省略**：
   - 只使用目标稿 `manuscript.md`、本组前作已定义的术语，或领域公认词汇；优先直接复用审稿人原问中的关键词。严禁自造生硬复合黑话或口语化比喻（如“原子桥”、“倒 V 型”、“peak at”、“linked to”）。
   - 宁可保留必要限定词与变量前缀，也不要为省字省略变量名或在正文中滥用非正式 `vs.` 缩写。
3. **数据图引用位置、图序推进与括号克制**：
   - 展开描述数据图走势、曲线对比或机理示意图时，图引用优先放句首（`As shown in Fig. R1(a–d), ...` / `As illustrated in Fig. R2(b), ...`），不习惯性地把核心数据图挂在句尾括注 `(Fig. RX)`；**但仅指明补充图件/分量图的提供位置时，用自然介词短语放句末更顺畅**（如 `The corresponding components are provided in Fig. R2.`），切勿强行倒装。
   - 每张嵌入回复信的图都须自然融入该问的物理论证中，**严禁**写“为方便您查阅，下方一并附上 Fig. RX”式生硬贴图句；解读多面板组合图时，正文叙述须严格按照图面板编号顺序推进（如 `(a–c) → (d, e) → (f, g)`），不来回跳号指代。
   - 括号仅用于正文/SI 定位、简短符号定义或极简并列数值，严禁在括号内塞完整补充句或两层嵌套说明。
4. **紧扣原问，不跑题、不抖露内部黑盒、指标统一且不自造数字**：
   - 审稿人问哪几个因素就直答哪几个，不自行发散或绕回未问及的因果；展示新方法或路径对比时，**先给已知基准态验证**，再给非平衡态新结果。
   - 仅向追问该细节的审稿人交代滤波、裁边等内部处理；不往回复正文堆砌审稿人未问到的内部流程与计算细枝末节（软件小版本号、合成校验测试等）；只讲图中有直接证据的结论。
   - 跨体系对比及回复信新图与正文已有图须**统一物理指标与定义口径**（如统一用全路径最大势垒而非分段势垒）；**严禁凭目测自造无明确定义或出处的定量分界**，也不塞入不支撑核心结论、读者看不出怎么算的中间统计数（无明显变化直接定性表述即可）。
5. **图表精简，图优于表**：
   - 优先用干净清爽的图展示趋势与对比，少用密密麻麻的大表格罗列数据；审稿人未要求的内部验证/敏感性汇总图不硬塞进回复信。
   - 回复信插图严格遵守 `p-plot-figure` 去 AI 痕迹硬标准（无图底灰色小字、无网格、主刻度 ≤ 7、子图 title 不加粗且字号与坐标轴相近、无花哨箭头注释框或多余底色、清爽图例；复杂多面板一律 PPT 组图导出）。
6. **自然段推进 + 独立行红字下划线收尾句（本组 AM 范式）**：
   - 短/中回复直接用连贯自然段推进，避免套用 `1. **粗体短语标题（括弧摘要）。**` 清单腔；遇争议不卑不亢，直接给边界与定量证据，不用机械套话。
   - 开场总体感谢简洁自然，不机械复述审稿人每一句夸奖，也不在总信开头塞超长数字流水账。
   - 每条涉及改稿的回复结尾**另起一段**，用本组 *Acta Mater.* 2026 惯用句式收口并精确指出稿件/SI 修改位置，如 `To comply with your suggestion, we have revised Section X (Page Y, Lines Z) to ...` 或 `To address your concern, we have added ... in Section X (Page Y, Lines Z).`（审阅与 Word 交付版中该段统一用**红色加下划线**标示；正文尚未排版前只写章节与图号，严禁编造页码行号）。**严禁在各问末尾直接粘贴大段蓝字改稿原文块**（修订稿正文已标蓝，审稿人按定位查阅即可；仅当审稿人明确要求逐字核对某句或极短单句纠错时才可例外）。
7. **标点、去模型腔、双语同步与科学诚实（直嵌 `language.md` 硬规则）**：
   - **标点纪律**：优先逗号，其次句号，**少用分号**（中英文凡能拆句或改逗号处一律不用分号）；**不用破折号**（`—`、`–`）插入解释或补充说明；**冒号尽量不用于句中引出解释或列举**（图注编号、比值、公式与标题除外）。
   - **严禁模型腔词汇（按词形严格生效）**：英文禁用 `delve, underscore, showcase, leverage, harness, foster, bolster, catalyze, unearth, illuminate, navigate, scrutinize, transcend, boast, embark, grapple, juxtapose, encompass, emphasize`；`intricate, meticulous, pivotal, nuanced, multifaceted, groundbreaking, innovative, transformative, invaluable, commendable, renowned, exhaustive, actionable`；`additionally, notably, seamlessly, profoundly, strategically, thoughtfully, undoubtedly, accurately`；`realm, tapestry, testament, journey, milestone, ecosystem, prowess, essence, intricacy, utilization`；`shed light on, deep dive, game changer, vital role, knowledge gap`（中文同步避开对应翻译腔与空洞强调词）。
   - 同时维护英文主稿与中文审阅净稿时，严格保持 1:1 逐段同步；每轮修改先将上一轮红字清黑，**仅将本轮新改词句标红（`#D93025`）**。
   - 压缩篇幅与去黑话时守住证据边界，不扭曲数据或拔高动词强度；凡新增文献与因果论述须先实读 PDF 原文核验。

## 典型回复结构（供节奏参照）

- **简明确认/纠错类**（1–2 段）：首句直接认同并说明核心改动 → 另起一段红字下划线 `To comply with your suggestion, we have ...` 指出正文/SI 修改位置。
- **方法重算/模型解释类**（2–3 段 + 精简图）：首段直面问题并给核心结论 → 中段句首引图用平实物理语言说明新方法与关键发现（少堆参数细节）→ 另起一段红字下划线收口句定位正文/SI 修改位置。
- **争议定量讨论类**（3–4 段 + 1 图/简表）：首段承认合理边界并给出主判断 → 中段按“实验 → 模拟/理论 → 独立佐证”自然推进 → 另起一段红字下划线收口句落盘改稿位置。

## 返修协作与防漏纪律

- **先定调再成文**：刚收到审稿意见、准备与导师讨论方案时，先给精简版逐条行动清单或原 PDF 精简批注，不先写长篇大论也不直接写回复信。
- **中文审阅先行与 Obsidian 友好**：长回复先出带大纲/锚点的中文审阅 `.md`（标题+自然段，禁宽表格与表内裸 `|` 防 Obsidian 跳光标），逻辑定稿后再 1:1 同步英文主稿。
- **批注快照与逐条核销**：项目在 Git 管理下，收到含作者行内批注（`==...==%%批注：...%%`）的文件后，**改前先提交一笔原始批注快照**再落改稿净稿；动手前先抽全量批注清单并核准所贴对象（具体图/段），禁止擅自转译批注对象，收尾逐条报告落点防漏。
- **审阅取舍与外发洁净**：吸收独立审阅（`p-reviewer`/Codex）意见时，主动区分“实锤必改”与“过度苛扣/违背已定口径（不盲从）”；外发导师或期刊前清除一切 AI 过程说明、占位套话及与源 `.md` 不一致的改写。
- **衔接正文改稿**：转入正文/SI 正式修订时，遵循 `p-article-polishing` 的“审稿返修最小必要改动（Surgical Revision）”边界，确保回复信承诺与正文/SI 改动双向闭环。

## 交付前自检

- [ ] 全文零跨审稿人互引（无 `see Response to Reviewer` / `见审稿人 X`）；跨审稿人共用图均独立顺序重编号；每问首次出现的关键符号/判据公式均已就地定义。
- [ ] 全文说人话、无自造术语、无随意省略变量名/限定词；展开数据图优先句首 `As shown/illustrated in Fig. ...`（无“为方便查阅下方附上”式贴图句）；多面板按图序展开不跳号。
- [ ] 无频繁括号夹带长解释或双层嵌套括号；紧扣原问，无未问及的内部细枝末节、目测自造阈值或无用中间统计数。
- [ ] 标点与语言合规：优先逗号和句号，全文少用分号，无破折号插入解释，无句中解释冒号，无 `language.md` 模型腔禁词。
- [ ] 每条改稿收尾句均另起一段、采用 `To comply with your suggestion / comments, ...` 规范句式（标红加下划线）并准确定位改稿处，末尾无冗余大段蓝字改稿原文粘贴块。
- [ ] 插图均符合 `p-plot-figure`（无底注灰字、无网格、子图 title 不加粗且字号匹配轴字体、主刻度 ≤ 7）；无臃肿数据罗列大表。
- [ ] 审稿人原文逐字保留；中英文 1:1 同步且仅本轮新改标红；作者批注已先留 Git 快照并逐条核销，无残留 AI 过程说明或占位套话；图/表编号全篇一致。
