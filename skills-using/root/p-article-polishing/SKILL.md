---
name: p-article-polishing
description: "ALWAYS invoke BEFORE planning, restructuring, polishing, or translating Chinese-to-English an academic manuscript, section, abstract, title, or figure caption. Do NOT invoke for a diagnosis-only request (that is p-article-evaluated), for a journal Response Letter (p-response-letter), or for non-academic prose. 触发：写或改英文论文、审稿返修改正文或SI、定 outline、重排结构、润色措辞、帮我写 Discussion、中文稿改成英文、写图注或题目。"
---

# P Article Polishing

写或改英文科研文章：先定主线与顺序，再改语言与句法。目标期刊体例、目标稿既有约定及作者指示高于默认规范。

## 触发与入口路由

支持隐式触发或显式调用（`/p-article-polishing`、`$p-article-polishing`）。只诊断交 `p-article-evaluated`，审稿回复交 `p-response-letter`。

- **架构 / 重排 / 新写章节 / 图注题目**：读 [references/structure.md](references/structure.md)。整节、整稿或重构先出 outline 确认再写；单段写作先定「段功能 | 证据落点 | 段尾结论」一行后直接写。
- **语言润色 / 中译英**：按下方准则改写，查动词强度、限定语或精准用词边界时读 [references/language.md](references/language.md)（先定意思再查表；中译英不增删科学含义与断言强度，含糊处先问不猜）。
- **审稿返修定点改稿**：仅改审稿锚点（`R#-Q#`）与必要邻接过渡，冻结其余已定稿章节、数值口径与术语；SI 坚持减法（能只放图+自包含图注就不写正文），从已定稿 RL 搬运到 SI/正文时逐字沿用已审定原句仅做最小语境替换（严禁另起炉灶改写或从旧 SI 草稿残留带货）。

## 核心优先准则（按优先级执行）

1. **零证据丢失与比较口径一致**
   - 保留全部定量数值组、误差、区间、条件、对照与 DOI；`respectively` 仅用于数量与顺序严格 1:1 对应。
   - 比较基准对准论点本身（趋势比趋势，不拿温度曲线直接比 0 K 标量）；跨量级倍差拆开表述，不隐去边界或零结果。
2. **读者优先：背景前移与真精简**
   - 将解释“为何简略”的前作背景、问题定义或动机**前移到具体新证据之前**，不删也不埋在段末；合并服务同一论点的碎段。
   - **果断删去无关主线的噪声**：内部脚本名/文件名/坏探针/试算、未问及的截断能或虚频收敛测试、图注级线条描述（如虚线颜色）与 `Figure X(b) shows` 逐 panel 导览，以及空泛套话（`deepen mechanistic understanding`、`tailoring the properties`）。
   - 正文只留主线结论与趋势，详参入 SI（`Section SX` 或 `Fig. SY` 单指不叠写，自然入句，不用句尾裸 `(Section SX).`）。
3. **主谓物理对齐与证据强度匹配**
   - 主语须能物理执行动词（重算应变分布而非重算薄膜、比较厚度数值而非薄膜实体）。
   - 动词匹配证据：`show` 直接呈现、`indicate` 受限解释、`suggest` 模型/间接、`confirm` 独立验证、`demonstrate` 多项证据；不用 `prove` 作默认动词，不堆叠 `may possibly`，不把 `not expected to` 升级为 `cannot / rule out`，不把单样本或 0 K 结果外推至全部体系。
   - 首现即定义自定义缩写、符号、参考态与判据（仅用 1–2 次的术语不建缩写；领域通用表征与模拟缩写如 `VASP`、`HRTEM`、`SAED`、`FFT` 在语境明确时**无需赘写全称**）；禁前向跳引后文才定义的符号。
4. **反冗长句法控制（无机械 ≤35 词硬上限）**
   - 打破多层 `which/whereas/with/thereby` 嵌套从句、绕口双重否定与塞满长句的括号；保持短中句节奏，**严禁**为凑短字数切碎清晰主动句或定位锚点。
   - 拆长句后，次句开头禁留裸 `This / It + verb` 或空壳名词化（`This decrease of ...`），改用前句具体物理主体作主语；句际遵守已知→新信息咬合，段尾留给推进主线的正面结论。
5. **洁净文本与导师定稿克制**
   - 原段已准确、直接、无语病或冗余时保持原样（`无需修改` 或极微调），不做同义词替换，不用模板覆盖导师简洁改写。
6. **术语锁、多方案对比与风格卫生**
   - 开工前 `grep` 锁定目标稿术语、符号、单位与动宾搭配；单句替换不盲目全文替换。
   - 当 framing、断言强度或强调重心有实质取舍时，给出 **2–3 个立意明显不同的选项**（标明侧重与代价，选项先经 `check_academic_prose.py -stdin` 校验）；要求单一净稿时直接交付干净版本。
   - 遵守 [references/language.md](references/language.md) 模型腔禁词与标点纪律（优先逗号句号，少分号，禁破折号/句中冒号）。

## 返修协作、格式与偏好回写

- **中文审阅与批注快照**：大段返修先出中文审阅 `.md`（禁宽表格）；处理 Git 下 `==...==%%批注：...%%` 先交原始批注快照再改净稿，逐条核销并确认已删句 0 复活、红蓝双色准确且 `$` 公式拆出 `<span>`。
- **默认体例**：`Section` 首字母大写；`Fig. 1(a)`、`Figs. 1(a-c)`（子图括号，句首可用 `Figure`）；补充材料加 `S`（`Fig. S1`、`Section S2`）。
- **协作模式（默认模式 3）**：模式 1 逐段问答；模式 2 直接交付净稿；模式 3 先列阻断问题（只问科学歧义、互斥强调或结构取舍，一次 ≤4 条），答复后完成润色。
- **偏好回写（`inbox.md`）**：若作者选择反映可复用偏好，追加写入 `<version_dir>/manuscript/inbox.md`（存在时，否则 `<doc_dir>/inbox.md`），记日期、原句、选项、选择与理由及目标条目，只追加不改旧条并报绝对路径（纯粘贴写入交付说明）。

## 交付与机检

- 落盘前跑 `python scripts/check_academic_prose.py <file.md> -mode manuscript`（仅检标色加 `-scope colored`），确认 `exit 0` 及 0 结构/禁词/超长(`>48w`)/CRLF 违规；新改文献结论前实读 PDF 核验，返修新增分析方法/指标（如 ICOBI）须同步核查并补引原始方法学文献。
- **零虚构红线**：严禁编造或擅自引入输入材料未提及的基准体系、对照材料、参数或数据。
