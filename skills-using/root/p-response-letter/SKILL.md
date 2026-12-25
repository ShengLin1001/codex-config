---
name: p-response-letter
description: "ALWAYS invoke BEFORE writing, rewriting, or polishing a journal Response Letter / Rebuttal for PJ, including revising individual reviewer answers or restructuring tone and layout. Do NOT invoke for ordinary manuscript drafting (use p-article-polishing) or code tasks. 触发：写 response letter、改审稿回复、大修回复信、润色审稿回复、回复审稿人意见、rebuttal 成文。"
---

# P Response Letter

撰写或修改期刊审稿回复信（Response Letter / Rebuttal），以自然、克制、独立自洽的顶刊实证风格为准，杜绝 AI 腔与流水账。

## 1. 文档切分（Response Letter vs Cover Letter）

- **Response Letter**：以 `# Point-by-point Response to the Reviewers` 开篇接 `## Reviewer #1`，用第二人称 `you / your` 与 `Response:`；**不放**日期、稿题、`Dear Editor`、高亮说明或落款，最后一条答完即止。
- **Cover Letter**：含日期、稿题稿号、`Dear Editor / Dr. <Name>,`、2 段极简正文、落款及按 `Reviewer #X, Comment #Y:` 列出的 `List of Changes`（与 RL 收口句 1:1 对齐）。每条以**具体物理改动为主语**（不写空泛的 `Equation (2) has been revised` 或 `expanded discussions`），配 `has been added / replaced / specified / updated / removed`；与 `Supplementary Material` 并列时大写 `revised Manuscript`。

## 2. 核心成文硬约束

1. **单问完全独立自洽**：
   - **严禁跨审稿人互引**（禁 `see Response to Reviewer #X`），相近问题各自独立简明作答，共用图独立按 `Fig. R#` 重编号。
   - **首现即定义**：每问首次提到符号、缩写或判据公式时就地定义（不拖到图注）。
   - 跨问同源方法复用 `manuscript.md` 或前问简洁短句，**删去**未问及的内部参数（脚本名、截断能差、虚频、裁边滤波细节）。
2. **读者优先顺序、坦诚归因与温和协商**：
   - **背景前移**：先直答核心结论，再将解释"为何原稿简略"的前作背景放在新证据之前，不删也不埋在段末；对比先闭合主体的"模拟↔实验"再对称引出对照。
   - **原稿未考察必须坦诚**：初投稿确未检验的因素严禁装作早已考虑，先坦承未专门检验并归功于审稿人（`In the originally submitted manuscript, we did not explicitly examine ... Following your comment, we ...`）。
   - **认账 / 揽责 / 协商**：真缺陷正式认账并给替代方案（禁 `You are right`、`abandoned`、`methodological error`）；误读先归因己方未标清再澄清（禁说教或全大写 `NOT`）；不采纳建议沿「认可概念 → 本体系物理证据 → 可比性先例」温和协商，禁 `We respectfully disagree`；**不用 `assessment` 指代审稿意见**（用 `point / comment / suggestion`）。
3. **零证据丢失与物理对齐**：
   - 保留全部分组数值、范围、误差与边界；确保主谓/动宾物理对齐（不写重算薄膜、条件施加、曲线比标量）及面板编号与实际图序严格一致。
   - 只讲直接证据支持结论，不跨量级混比，不将未测条件外推为 `cannot / rule out`，不自造阈值或无用统计数。
4. **DOI 文献规范**：
   - 正文引用统一 `(https://doi.org/...)`（**禁裸 `Ref. [X]`**）。支持核心论点需直引原句时另起独立句 `“<i>...</i>” (https://doi.org/...)`；若按要求精简不引原句，**保留简洁物理概括与全部 DOI**；多 DOI 并列防 Word 大空隙时用短引文蓝字超链接。
5. **清晰句法、图件与收尾定位句（无机械 ≤35 词上限）**：
   - 避免多层嵌套从句、双重否定与长括号；拆句后次句用**具体物理主体**（禁裸 `This/It + verb`）；**严禁为压字数切碎清晰主动句或收口定位句**。
   - 数据走势图放句首（`As shown in Fig. R1(a–d), ...`），纯定位补充图放句末（`... are provided in Fig. R2.`）；图优于表，图面遵守 `p-plot-figure`；中长回复可精选 1 句核心论断加 `<u>...</u>`。
   - **收尾定位句**：改稿回复结尾**另起一段**，按语气选 **`To address your concern, ...`**（质疑/指错）或 **`To comply with your suggestion(s), ...`**（建议/补充），红字加下划线精确锚定 diff 章节/图/页行（未排版不编页码），不与前段复读修改清单，文末不贴大段蓝字改稿原文。
6. **去模型腔、标点与多方案对比**：
   - 遵守 `p-article-polishing/references/language.md` 模型腔禁词与标点纪律（少分号，禁破折号/句中冒号）；存在策略或语气取舍时提供 **2–3 个立意明显不同的选项**（标明侧重与代价）。

## 3. 返修协作、`inbox.md` 回写与交付自检

- **批注与边界**：Git 下处理 `==...==%%批注：...%%` 先交原始快照再改净稿；合作者黑字原句仅补空与去对抗表述，审阅版仅新增/改写标红；中英文 1:1 同步且 `$` 公式拆出 `<span>`。
- **偏好回写（`inbox.md`）**：审稿或导师反馈反映可复用偏好时，追加写入 `<version_dir>/manuscript/inbox.md`（存在时，否则 `<doc_dir>/inbox.md`），记录日期、原句、选项、选择与理由及目标条目，只追加不改旧条并报绝对路径（纯粘贴写入交付说明）。
- **交付门禁**：跑 `python ../p-article-polishing/scripts/check_academic_prose.py <rl.md> -mode rl` 确认 `exit 0`（零结构/裸 `Ref.`/禁词/标点/超限`>45w`违规）。
