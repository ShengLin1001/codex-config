---
name: p-response-letter
description: "ALWAYS invoke BEFORE writing, rewriting, or polishing a journal Response Letter / Rebuttal for PJ, including revising individual reviewer answers or restructuring tone and layout. Do NOT invoke for ordinary manuscript drafting (use p-article-polishing) or code tasks. 触发：写 response letter、改审稿回复、大修回复信、润色审稿回复、回复审稿人意见、rebuttal 成文。"
---

# P Response Letter

给 PJ 撰写或修改期刊审稿回复信（Response Letter / Point-by-Point Rebuttal）时，**以自然、克制、独立自洽的顶刊实证风格为标准**（参照本组 *Acta Materialia* 2026 高扬老师审改终稿与 *Nature*/*Nat. Commun.* 公开同行评审语料），杜绝 AI 味与技术报告式流水账。

## 文档切分与人称（Cover Letter vs Response Letter）

- **Response Letter 只做纯学术点对点对话**：以 `# Point-by-point Response to the Reviewers` 直接开篇接 `## Reviewer #1`，**不放**日期、稿题稿号、`Dear Editor`、修订高亮说明、全稿改动总表及文末落款签名；最后一条回复答完即止。全篇默认统一采用第二人称 `you / your` 与 `Response:`（同篇不混用人称）。
- **返修 Cover Letter 独立成文面向编辑**：含日期、稿题稿号、`Dear Editor / Dr. <Name>,`、2 段极简正文（致谢编辑与审稿人、概括实质修订、交代修订稿高亮方式与随附逐点回复）、通讯作者落款，并在**落款下方附按 `Reviewer #X, Comment #Y:` 逐条列出的 List of Changes**（与 RL 收口句 1:1 对齐，不合并跨审稿人条目；遵循导师平实客体主语句式——以具体改动内容作主语配合 `has been added / replaced / specified / updated / removed`，避用 `expanded` 等泛化修饰；与 `Supplementary Material` 并列或指代修订稿实体时大写 `revised Manuscript`，普通叙述保持小写 `manuscript`）。

## 成文硬约束（反 AI 痕迹）

1. **单条回复完全独立自洽**：
   - **严禁跨审稿人互引**（绝不写 `see Response to Reviewer #X`、`详见对审稿人 X 的回复`）。每位审稿人通常只看自己的问题区，若多位审稿人问到相近问题，在各自回复中独立、简明地完整作答；若需展示同一张图，在各自回复下按全篇顺序独立重编号放图，不写“重复附上”。
   - **单问首次出现即定义符号/公式**：每条回复既然独立阅读，凡该问内用到的关键符号、缩写或判据公式（如相变能差、费米能级、层错能符号等），必须在该条回复**第一次提到对应概念时**附上定义，不可拖到后文才补写，也不得默认审稿人看过其他问题。
   - **允许且鼓励定位正文修改位置**（如 `(Section 3.2, Figs. 5 and 6)`、`(Page 11, Lines 423–425)`）；讨论正文已有图时，必要时可直接裁取或自由组合正文对应子图嵌入回复信，方便审稿人就地对照。
   - **跨问同源表述直接复用**：不同问题涉及同一方法、实验设定或定义（如 GPA 流程、参数口径）时，优先直接复用 `manuscript.md` 或前问已审定的简洁短句，保持全篇口径一致，不另起炉灶重写长难句或额外堆砌未问及的细节。
   - **文献统一用 DOI URL 与原句直引范式（本组 AM 2026 标准）**：回复信正文引用文献（含自引）统一采用 `(https://doi.org/...)` 格式，**不裸写** `(Ref. [X])` 或 `(Ref. [X], Author et al., Journal...)`；当用外部文献直接支撑回复论点时，先用平实陈述点出观点，再另起完整独立句以斜体双引号原样引出经原文 PDF 核验的原句并紧跟 DOI（如 `“<i>...</i>” (https://doi.org/...)`），既防张冠李戴，也不得用 `As they noted, "..."` 夹拼长句。**DOI 超链接美观与赋蓝硬约束**：全文全部 DOI 链接（含导 Word 后成品）必须保持可点击超链接、蓝字 `#0070C0` 与单下划线；单条引用保持 `(https://doi.org/...)`，但**多条 DOI 并列（≥2–3 条）引起 Word 两端对齐行内大空隙时**，改为短引文蓝字超链接（如 `([*Nat. Commun.* 2025](https://doi.org/...); [*Acta Mater.* 2026](https://doi.org/...))`，各带真实 DOI 链接）。
2. **说人话，禁造自创术语，不随意省略**：
   - 只使用目标稿 `manuscript.md`、本组前作已定义的术语，或领域公认词汇；优先直接复用审稿人原问中的关键词。严禁自造生硬复合黑话或口语化比喻（如“原子桥”、“倒 V 型”、“peak at”、“linked to”）。
   - 宁可保留必要限定词与变量前缀，也不要为省字省略变量名或在正文中滥用非正式 `vs.` 缩写；避用中式泛指 `that/these/those`（优先 `the + 具体名词`）、名词前多余计数词（`For the Au films` 优于 `For the four Au films`）与空泛前缀 `Across our ...`。回复中**不用 `assessment` 指代审稿人意见**（改用 `point` / `comment` / `suggestion`）；返修表达“再次执行某研究动作”时，遵循导师习惯加连字符（如 `re-clarified`、`re-calculated`、`re-evaluated`），不用于已词汇化常规词（`reconstructed / revised / relaxed / reduced`）。
3. **数据图引用位置、图序推进与括号克制**：
   - 展开描述数据图走势、曲线对比或机理示意图时，图引用优先放句首（`As shown in Fig. R1(a–d), ...` / `As illustrated in Fig. R2(b), ...`），不习惯性地把核心数据图挂在句尾括注 `(Fig. RX)`；**但仅指明补充图件/分量图的提供位置时，用自然介词短语放句末更顺畅**（如 `The corresponding components are provided in Fig. R2.`），切勿强行倒装。
   - 每张嵌入回复信的图都须自然融入该问的物理论证中，**严禁**写“为方便您查阅，下方一并附上 Fig. RX”式生硬贴图句；解读多面板组合图时，正文叙述须严格按照图面板编号顺序推进（如 `(a–c) → (d, e) → (f, g)`），不来回跳号指代。
   - 括号仅用于正文/SI 定位、简短符号定义或极简并列数值，严禁在括号内塞完整补充句或两层嵌套说明。
4. **紧扣原问，不跑题、不抖露内部黑盒、指标统一且不自造数字**：
   - 审稿人问哪几个因素就直答哪几个，不自行发散或绕回未问及的因果；展示新方法或路径对比时，**先给已知基准态验证**，再给非平衡态新结果；引用前人文献对比时优先正面肯定其适用机理再过渡到己方证据，避免抓着前人配图次要偏差做对抗式批驳。
   - 仅向追问该细节的审稿人交代滤波、裁边等内部处理；不往回复正文堆砌审稿人未问到的内部流程与计算细枝末节（软件小版本号、合成校验测试等）；只讲图中有直接证据的结论。
   - 跨体系对比及回复信新图与正文已有图须**统一物理指标与定义口径**（如统一用全路径最大势垒而非分段势垒）；**严禁凭目测自造无明确定义或出处的定量分界**，也不塞入不支撑核心结论、读者看不出怎么算的中间统计数（无明显变化直接定性表述即可）。
5. **图表精简，图优于表**：
   - 优先用干净清爽的图展示趋势与对比，少用密密麻麻的大表格罗列数据；审稿人未要求的内部验证/敏感性汇总图不硬塞进回复信。
   - 回复信插图严格遵守 `p-plot-figure` 去 AI 痕迹硬标准（无图底灰色小字、无网格、主刻度 ≤ 7、子图 title 不加粗且字号与坐标轴相近、无花哨箭头注释框或多余底色、清爽图例；复杂多面板一律 PPT 组图导出）。
6. **对话感、人味与独立行红字下划线收尾句（本组 AM / NC 范式）**：
   - **总评与分问“接梗、分级致谢、去自说自话”**：每位审稿人的总评回应先承接对方具体评价与立场（肯定项/大修要求/保守态度），再用 1 句概括针对该审稿人所做的实质工作（**不逐字复述对方夸奖**），以 `Below are our point-by-point responses, and the corresponding revisions are highlighted in the revised manuscript.` 过渡；各问按轻重**分级致谢**（难题具象致谢，小勘误/消歧/直接认同可省去致谢直答）；避免用连续设问句自问自答或背诵论文目录，优先用陈述句或 `In short` 先给总判并咬合审稿人原词与推理链；长文采用轻动作转承（`First, we examine... Next, we compare...`）推进，不靠 `As shown in` / `Moreover` 机械排比，也不把图上清晰可见的几十个数字逐一念成流水账。
   - **真错正式认账、误读揽责、坦诚边界与温和协商**：遇真缺陷首句用正式礼貌学术语气直接认账并说明替代方案（如 `Thank you for pointing out this methodological error. We have replaced ...`，**忌口语化的 `You are right...` 或 `abandoned`**），零辩解；**遇原稿确未考察的机制或因素，严禁直接科普式开讲（仿佛原稿本来就考虑过）**，须先坦诚承认初投稿未专门检验并把推进归功于审稿人启发（如 `We agree with your observation. In the originally submitted manuscript, we did not explicitly examine ... Following your comment, we analyzed ...`），在补算使两类结果对齐后自然再次致谢；具体细节补问类条目仍保留简短礼貌开场致谢（如 `Thank you for pointing out these missing experimental details.`），不生硬省略；遇审稿人误读原稿或图件，先归因于己方原稿/原图未标清（`which may have led to this misunderstanding`）再温和澄清，**严禁科普说教或全大写 `NOT` 强硬反驳**；坦诚交代历史简写原因、算力/实验极限与未重算边界（外推须补物理因果桥接，不装全能）；不采纳修改建议时沿「认可概念定义 → 本体系主导物理证据 → 替代指标破坏文献可比性 → 同类先例」温和协商，禁生硬写出 `We respectfully disagree`。含大段推导时主答保持 2–3 段聚焦对话，完整推导后置同问末尾 `Details on ...:` 小节。
   - **自然段推进、句长节奏与收口句零复读**：短/中回复直接用连贯自然段推进，避免套用 `1. **粗体短语标题（括弧摘要）。**` 清单腔；展开定量对比时，先闭合同一主角的“模拟↔实验”主线再用 `By contrast` 等对称引出对照组；英文正文以短中句交替为主（平均 16–22 词、P90 ≤ 32 词、`>35` 词预警、`>45` 词硬拆，不连续 4 句超 28 词，避免单句连续挂接两层以上 `which/whereas/with/thereby` 从句或独立事实）。**拆长句时严禁在次句开头留指代不清的裸 `This` / `It` 或生硬名词化（如 `This decrease of ...`）**，优先直接将前句具体物理主体作主语（如前句 `enlarge d_i^min` → 次句 `The enlarged d_i^min relieves ...`），其次用 `This + 精准物理/动作名词`（如 `This symmetry splitting ...`）或因果连词加显式主体。
   - **重点结论句下划线强调**：每条中长回复可精选 **1 句**最核心论断或结论加单下划线 `<u>...</u>` 便于审稿人抓重点（不滥用，区别于段末红字下划线改稿定位句）。
   - **收尾定位句（本组 AM 范式，按审稿人语气选 `concern` vs `suggestion`）**：多段涉及改稿的回复结尾**另起一段**，严格按审稿人原问语气选用起手式——面对质疑、方法学指错或唯一性怀疑用 **`To address your concern, ...`**，面对建设性修改或补充要求用 **`To comply with your suggestion(s), ...`**（避免笼统套用 `comments`）——精确指出稿件/SI 修改位置（指代修订稿实体时依导师习惯大写 `revised Manuscript`，普通叙述仍小写 `manuscript`；含已定稿连续 `Page X, Lines Y–Z`；审阅与 Word 交付版统一用**红色加下划线**；未排版前只写章节与图号，严禁编造页码行号）；极短单段答复可将定位句接于同段末句，纯释疑且不改稿的条目答透即止；正文与收口句不紧邻双重复读（修改章节清单只在收口句说一次），动词（`added / revised / clarified`）严格核对正文实际 diff 零虚报；图号/引文类勘误顺手全稿通查并附一句确认。**严禁在各问末尾直接粘贴大段蓝字改稿原文块**（仅审稿人要求逐字核对极短单句时例外）。
7. **标点、去模型腔、双语同步与科学诚实（直嵌 `language.md` 硬规则）**：
   - **标点纪律**：优先逗号，其次句号，**少用分号**（中英文凡能拆句或改逗号处一律不用分号）；**不用破折号**（`—`、`–`）插入解释或补充说明；**冒号尽量不用于句中引出解释或列举**（图注编号、比值、公式与标题除外）。
   - **严禁模型腔词汇（按词形严格生效）**：英文禁用 `delve, underscore, showcase, leverage, harness, foster, bolster, catalyze, unearth, illuminate, navigate, scrutinize, transcend, boast, embark, grapple, juxtapose, encompass, emphasize`；`intricate, meticulous, pivotal, nuanced, multifaceted, groundbreaking, innovative, transformative, invaluable, commendable, renowned, exhaustive, actionable`；`additionally, notably, seamlessly, profoundly, strategically, thoughtfully, undoubtedly, accurately`；`realm, tapestry, testament, journey, milestone, ecosystem, prowess, essence, intricacy, utilization`；`shed light on, deep dive, game changer, vital role, knowledge gap`（中文同步避开对应翻译腔与空洞强调词）。
   - 同时维护英文主稿与中文审阅净稿时，严格保持 1:1 逐段同步；每轮修改先将上一轮红字清黑，按改前快照做**词级最小标红（`#D93025`，严禁整段飘红）**；若常驻红字下划线收口段内有本轮新改词句，用深绿下划线 `<u><span style="color:#0B8043">...</span></u>` 区分过程修改（导 Word 时由 `md2word_rl.py` 自动归红防泄绿）；若多轮精细审阅中需同时区分合作者/原稿、前轮已核准改动与本轮新改，采用**三色分层**（原稿黑 / 前轮核准蓝 / 本轮新改红），且**公式与 Markdown 粗斜体均须拆出 `<span>`**（公式用 `$\color{...}{...}$`、斜体用 `<i>...</i>`、粗体 `**` 放 `<span>` 外）防 Obsidian 露源码；例外：遇用户尚未审阅的文档或并行会话遗留红字，未经确认不得擅自清黑或转蓝。
   - 压缩篇幅与去黑话时守住证据边界，不扭曲数据或拔高动词强度；跨量级数值对比严禁混写进同一倍数短语（如 5 倍与 150 倍须拆分表述，并避用易生 1+N 歧义的 `times higher than`）；凡新增文献与因果论述须先实读 PDF 原文核验；对比实验与模拟图像须核实实空间特征与明暗极性一致，不单凭单一衍生比值宣称吻合。

## 典型回复结构（供节奏参照）

- **简明确认/纠错类**（1–2 段）：首句直接认同并说明核心改动 → 另起一段红字下划线 `To comply with your suggestion, we have ...` 指出正文/SI 修改位置。
- **方法重算/模型解释类**（2–3 段 + 精简图）：首段直面问题并给核心结论 → 中段句首引图用平实物理语言说明新方法与关键发现（少堆参数细节）→ 另起一段红字下划线收口句定位正文/SI 修改位置。
- **争议定量讨论类**（3–4 段 + 1 图/简表）：首段承认合理边界并给出主判断 → 中段按“实验 → 模拟/理论 → 独立佐证”自然推进 → 另起一段红字下划线收口句落盘改稿位置。

## 返修协作与防漏纪律

- **先定调再成文**：刚收到审稿意见、准备与导师讨论方案时，先给精简版逐条行动清单或原 PDF 精简批注，不先写长篇大论也不直接写回复信。
- **中文审阅先行与 Obsidian 友好**：长回复先出带大纲/锚点的中文审阅 `.md`（标题+自然段，禁宽表格与表内裸 `|` 防 Obsidian 跳光标），逻辑定稿后再 1:1 同步英文主稿。
- **批注快照与逐条核销**：项目在 Git 管理下，收到含作者行内批注（`==...==%%批注：...%%`）的文件后，**改前先提交一笔原始批注快照**再落改稿净稿；动手前先抽全量批注清单并核准所贴对象（具体图/段），禁止擅自转译批注对象，收尾逐条报告落点防漏。
- **已审定段落与合作者原稿边界**：因数据对齐同步修改已审定回复段落时，仅改对应数值或词组，严禁顺手塞入方法细节括注；整合合作者实验段落默认保留其原结构与表述，仅在预留空位补齐精确测量数据与规范引用并去除有风险的对抗性表述，不代为润色改写文风、不擅自补写额外自辩段，且审阅版必须将与合作者一致的原句恢复黑字、仅我方新增/填空/改写标红（严禁整段标红）。
- **审阅取舍与外发洁净**：吸收独立审阅（`p-reviewer`/Codex）、句段写作审校（`p-prose-editor`）或导师视角模拟审阅（`p-advisor-gaoyang`）意见时，主动分流——零风险硬错直接吸收，涉及合作者原句、关键取舍或违背已定口径的项交作者拍板不盲从；外发导师或期刊前清除一切 AI 过程说明、占位套话及与源 `.md` 不一致的改写。
- **子代理规则透传与回收机检**：委派写作、绘图或审阅 subagent 时，必须在 prompt 显式透传本 skill 与项目 `.agents/rules/writing-style-preferences.md`（若存在），回收草稿后先跑 `check_academic_prose.py -mode rl` 再合稿。
- **衔接正文改稿**：转入正文/SI 正式修订时，遵循 `p-article-polishing` 的“审稿返修最小必要改动（Surgical Revision）”边界，确保回复信承诺与正文/SI 改动双向闭环。

## 交付前自检

- [ ] **必跑确定性机检并确认 `exit 0`**：运行 `python ../p-article-polishing/scripts/check_academic_prose.py <rl.md> -mode rl`（核查 `>45w=0`、Obsidian HTML/LaTeX 标签安全、图链有效、模型腔禁词、标点与裸 `Ref. [X]` 均为 `0`；中文同步稿同跑以验标签与图链）。
- [ ] Cover Letter 与 Response Letter 职责已严格切分（RL 顶部无 `Dear Editor`/元数据/草稿注、末尾无落款；总评回应不逐字复述夸奖；正文与收口句无紧邻复读，无连续设问句自问自答）。
- [ ] 全文零跨审稿人互引（无 `see Response to Reviewer` / `见审稿人 X`）；跨审稿人共用图均独立顺序重编号；每问首次出现的关键符号、缩写与判据公式均在首现处就地定义（不拖到图注才补）。
- [ ] 全文说人话、无自造术语、无随意省略变量名/限定词；展开数据图优先句首 `As shown/illustrated in Fig. ...`（无“为方便查阅下方附上”式贴图句）；多面板按图序展开不跳号。
- [ ] 无频繁括号夹带长解释或双层嵌套括号；紧扣原问，无未问及的内部细枝末节、目测自造阈值或无用中间统计数。
- [ ] 标点与语言合规：优先逗号和句号，全文少用分号，无破折号插入解释，无句中解释冒号，无 `language.md` 模型腔禁词。
- [ ] 每条改稿收尾句均另起一段、按审稿人语气选用 `To address your concern, ...` 或 `To comply with your suggestion(s), ...`（标红加下划线）并准确定位改稿处，末尾无冗余大段蓝字改稿原文粘贴块；全文文献引用均已统一为蓝字下划线 DOI 超链接（单条 `(https://doi.org/...)`，并列多条防 Word 两端对齐大空隙时改短引文蓝字超链接，无裸 `Ref. [X]`）。
- [ ] 插图均符合 `p-plot-figure`（无底注灰字、无网格、子图 title 不加粗且字号匹配轴字体、主刻度 ≤ 7）；无臃肿数据罗列大表。
- [ ] 审稿人原文逐字保留；中英文 1:1 同步且仅本轮新改标红；作者批注已先留 Git 快照并逐条核销，无残留 AI 过程说明或占位套话；图/表编号全篇一致。
