---
name: p-md2word
description: "ALWAYS invoke BEFORE converting a Markdown Response Letter, rebuttal, or academic manuscript into a Word (.docx) document for PJ, auditing returned Word Track Changes/comments/silent edits, injecting surgical Track Changes edits into an existing MathType-OLE .docx, or tuning Word typography, fixed line spacing, native subscripts/superscripts, LaTeX/OMML/VisualTeX MathType formulas, Navigation Pane headings (Reviewer/Question/Figure/Table), DOI reference hyperlinks, and figure layout/compression. Do NOT generate, audit, reformat, or batch-edit an academic .docx without loading this skill first. 触发：md 转 word、生成 word 版、导出 docx、审稿回复 word、response letter word、word 审阅模式、修订模式合稿、检查导师返稿、静默修改审计、发导师审阅版、word 排版、word 固定行距、word 公式、word 导航栏标题、word 上下标、word 超链接、VisualTeX、word 压缩、p-md2word。"
---

# P MD2Word

将 PJ 的 Markdown 审稿回复信（Response Letter）或学术文稿高保真转为出版级 Word（`.docx`）。版式基线对齐本组 *Acta Materialia* 2026 审改终稿，跨平台兼容 Windows 与 macOS Word，并原生兼容 **VisualTeX（Windows）一键转原生 MathType 7 OLE（`Equation.DSMT4`）**。

## 边界

- Markdown 是内容权威源，`.docx` 是派生物；转换过程只做排版映射、选段过滤、引用超链接注入与 `-blank_closing_tail` 结尾截断，**不改动源 `.md` 文本与数据**。
- 跨平台运行（Windows + macOS）：脚本依赖 `python-docx`、`Pillow`、`lxml` 与 `pandoc`（优先系统 `pandoc`，否则回退 `pypandoc-binary` 内置二进制）。在 Windows 如需 MathType 7 风格原生 OLE 公式，先由脚本导出 MathType 兼容 OMML 底稿，再用已安装的 **VisualTeX**（`D:\software\office\VisualTeX\`）Word 加载项一键「OMML → MathType OLE」批量转换。

## 核心排版规范（AM 2026 基线 + 本组硬约束）

### 1. 页面、字体与样式级固定行距（含公式行距防抖动）
- **纸张与边距**：A4 纵向（`21.0 × 29.7 cm`），页边距上/下 `2.54 cm`、左/右 `3.175 cm`（可用版心宽度 `14.65 cm`）。
- **页眉与页脚**：无页眉；默认页脚居中放纯数字页码（`PAGE` 域，Times New Roman `9 pt`，单倍行距）。
- **全篇字体与字号**：西文（`ascii` / `hAnsi` / `cs`）统一 **`Times New Roman`**，东亚字体槽（`eastAsia`）设 `宋体`；全篇统一 **`12 pt`**，两端对齐（`justify`），段前/段后 `0 pt`。
- **样式级固定行距（硬约束）**：
  - 含 MathType / OMML 行内公式时若用倍行距，不同公式高度会导致同段行距忽宽忽窄。必须在 **`docDefaults`、`Normal`、`Heading 1`、`Heading 2`、`Heading 3` 样式层与段落层统一设定固定行距（`lineRule="exact"`，默认 `24.0 pt` / `480 twips`，对齐 AM 2026 的 `23.5–25 pt` 基线，可用 `-line_spacing_pt` 微调）**。
  - **插图段与独立行间公式段例外（防裁切红线）**：内联图片所在段以及单独成行的行间公式段（`$$...$$` / `<m:oMathPara>` / 独立居中 MathType 行间公式）**严禁**设 `exact` 固定行距（否则图片或高分式/矩阵会被裁成 24 pt 细条），必须显式设回**单倍行距（`SINGLE / 1.0`）**，行间公式段辅以段前/段后 `6 pt` 留白。
  - **行内分式禁止上下堆叠**：行内公式（`$...$`）严禁使用上下分子分母堆叠分式（如 `\frac{a}{6}` 在 MathType OLE 中高达 `31.15 pt`，必然超出 `24 pt` 固定行距被截断）；脚本自动将行内 `\frac{A}{B}` 扁平化为线性斜杠形式（`a/6`、`(a+b)/c`）。真正复杂、必须上下堆叠的分式应独立成行作为行间公式（`$$...$$`，单倍行距）排版。
  - **正文 Manuscript vs 回复信 RL 版式基线（对齐 AM 2026）**：

| 文档类型 | 固定行距 | 修订标色 | 关键节点分页 |
|---|---|---|---|
| **Response Letter** | **`24.0 pt`** | 蓝字正文引文 + 红字下划线收尾句 | 除首个外每个 `Reviewer #N` 前分页；同一审稿人下除第 1 条外每个 `Question` 前自动段前分页（`page_break_before`），使每条问题从页顶起 |
| **Manuscript（审改稿）** | **`21.0 pt`**（接近单倍，且安全包住 `b_{30°}/b_{90°}` 等行内 OLE 不裁切；首页纯文本 Abstract/Keywords 可用 `16.5 pt` 防 Keywords 掉第 2 页） | 黑字 + **黄底高亮**（`<w:highlight w:val="yellow"/>`；注：VisualTeX 转 MathType OLE 会重建 `<w:r><w:object>` 并剥离 OMML 内 `<w:highlight>`，正文保持黄底、OLE 为白底 WMF 不影响审读） | `1. Introduction`、`Table`、`Figures` 与每张独立图、`References` 前强制分页 |
| **Cover Letter（返修信）** | **`24.0 pt`**（页眉校徽横标段必设单倍行距防裁切；右上发件块 `10.5 pt / 17.5 pt`） | 纯黑净稿（无审阅标色） | 第 1 页完整落信件正文与落款；第 2 页起 `Heading 1` `List of Changes` 强制分页，逐条 `Heading 2` 改动项**不**逐条分页（`keep_together=True` 防单条跨页断行；脚本 `scripts/md2word_coverletter.py`） |

  - 导出正文审改稿后，必须以 `check_word_rl.py` 实测 `ole_exact_clip == 0` 并抽检 PDF 页面，确认 `b_{30°}`/`b_{90°}` 与带上划线公式无顶部/底部裁切（绝不盲目套用 `16.3 pt` 压裁公式）。

### 2. 三级导航栏大纲与内容角色样式表

| 角色 | Word 样式 / 导航层级 | 字体与字号 | 颜色 | 字形 / 边框 | 缩进 / 分页 |
|---|---|---|---|---|---|
| 文档总标题 | `Normal` | TNR `12 pt` | 黑 `#000000` | **加粗** | 无缩进，后接 1 空段 |
| `Reviewer #N` 标题 | **`Heading 1`**（导航 1 级） | TNR `12 pt` | 黑 `#000000` | **加粗 + 单下划线** | 无缩进，`keep_with_next=True`（除首节外默认新页起） |
| 审稿人总评 | `Normal` | TNR `12 pt` | 深蓝 `#2F5496` | *斜体* | 无缩进，逐字保留原文 |
| **每条审稿人问题（首段）** | **`Heading 2`**（导航 2 级） | TNR `12 pt` | 深蓝 `#2F5496` | *斜体*（不额外插冗余标题行） | 无缩进，`keep_with_next=True`，同审稿人第 2 条起默认段前分页（`-no_question_page_break` 可关）；多段续段用 `Normal` 防重复进大纲 |
| **每张图注 / 表格标题** | **`Heading 3`**（导航 3 级） | TNR `12 pt` | 黑 `#000000` | **`Fig. R<N>. <首句>.` / `Table R<N>.` 加粗 + `(a)` `(a–c)` 子图号加粗** | 无缩进，图注 `keep_together=True`、表标题 `keep_with_next=True` |
| 作者回复首段 | `Normal` | TNR `12 pt` | 黑 `#000000` | 仅同行 **`Response:` 加粗** | **无缩进** |
| 作者回复后续自然段 | `Normal` | TNR `12 pt` | 黑 `#000000` | 正体 | **首行缩进 2 字符（`0.85 cm` / `480 twips`）** |
| 改稿位置收尾句 | `Normal` | TNR `12 pt` | 纯红 **`#FF0000`** | **单下划线**（另起独立一段） | 首行缩进 `0.85 cm`；未改完正文时可加 `-blank_closing_tail` 截断为 `, we …` |
| 拟修订正文引文块 | `Normal` | TNR `12 pt` | 蓝 **`#0070C0`** | 正体 + 左细蓝竖线 | 左缩进 `0.85 cm` |
| 括号引用文献超链接 | `<w:hyperlink>` | TNR `12 pt` | 蓝 **`#0070C0`** | **单下划线**（保留期刊名斜体） | 指向核验过的真实 `https://doi.org/...` 或官网 URL |

- **清理 `Heading 1/2/3` 主题属性**：必须剥离 `styles.xml` 中 `Heading 1/2/3` 的 `asciiTheme`/`themeColor` 并覆写为 `Times New Roman 12 pt` 与对应颜色，外观与普通段/图注完全一致，不冒出 Calibri 大蓝字。
- **去审阅标红原则**：Markdown 审阅草稿中用 `<span style="color:#D93025">` 或公式内 `$\color{#D93025}{...}$` 标出的单轮临时 diff 红字，导出干净 Word 时默认剥离并还原黑字（加 `-keep_diff_red` 才保留）；仅 `<u><span style="color:#D93025">...</span></u>` 独立行改稿收尾句始终输出为 `#FF0000` 红字加下划线。

### 3. 公式规范（纯数字分流 + 正斜体纪律 + VisualTeX MathType OLE 兼容）
- **纯标量/纯单位回正文 TNR，不进公式框**：`$7.2$`、`$-3.3\%$`、`$0.297\text{ nm}$`、`$187.4\text{ mJ/m}^2$`、`$30^\circ$`、`$(111)$`、`$[0001]$`、`$\mathrm{ICOBI}$` 等不含数学变量的纯数字、单位与无上划线晶面指数，直接用 **Times New Roman + 原生 `<w:vertAlign>`** 输出（严禁 `<w:position>` 位置偏移假上下标与 Unicode 假上下标 `²³₀₁`），避免把普通数字变成多余的 OLE 框。
- **全部真公式走 Pandoc 批量 LaTeX → Word OMML**：
  - **上下标正斜体统一（硬约束）**：
    - 专有名词/描述性文字下标与数字必须**正体**（如 $E_{\mathrm{F}}$ 费米能、$C_{\mathrm{s}}$ 球差系数、$E_{\mathrm{Barrier}}$、$\gamma_{\mathrm{usf}}$、$\Delta E_0^{\mathrm{H-F}}$、$\mathbf{b}_{30^\circ}$ 中的 `30°` 与 `90°`）；
    - 仅运行数学指标/坐标轴用*斜体*（如 $d_i^{\min}$ 中的 $i$、$\varepsilon_{xx}/\varepsilon_{yy}/\varepsilon_{xy}$ 中的 $x, y$）。
    - **禁止把图注外层加粗 `<w:b/>` 注入 OMML `<w:rPr>`，且必须给纯数字 `<m:r>` 显式加 `<m:sty m:val="p"/>`**：否则 VisualTeX 转 MathType MTEF 时会把加粗图注中的 `b_{30°}`/`b_{90°}` 数字误转为斜体。
  - **Pandoc + VisualTeX MathType OLE（`Equation.DSMT4`）七项必做兼容规则**：
    1. **修补 Pandoc schema 违规**：删除与 `<m:nor/>` 共存的 `<m:sty>`，并修复 Pandoc 矩阵 `<m:mcPr>`（`CT_MCPr`）子元素顺序确保 `<m:count>` 在 `<m:mcJc>` 之前（否则 `officecli validate` 报错）。
    2. **保留 `U+203E` 上划线**：`<m:accPr><m:chr m:val="‾"/>` 必须保持 `U+203E`（或 `U+00AF`），**绝不**改为 `U+0304`；VisualTeX `MathTypeMtefTemplates.cs` 仅把 `U+203E/U+00AF` 映射为 MathType 原生 `TemplateOverbar`，`U+0304` 会变黑菱形问号。
    3. **垂直号 `U+27C2` → `U+22A5`**：Pandoc 对 `\perp` 输出 `U+27C2`（`⟂`），MathType 8-bit `Symbol` 字体只认 `U+22A5`（`⊥`），必须替换。
    4. **公式末尾 `\text{ \AA}` 剥离到正文 TNR**：MathType 8-bit 文本编码无法直接映射公式内的 `Å`（`U+00C5`）会变 `?`，自动剥离为公式后紧跟的 TNR `" Å"`。
    5. **公式内 `–`（`U+2013`）转 ASCII `-`**：防止 `1\text{–}10\,b^3`、`2.30\text{–}2.80` 在 MathType MTEF 中变 `?`。
    6. **正体粗体 `\mathbf`**：源码含 `\mathbf` 且不含 `\boldsymbol`/`\bm` 时将 Pandoc 的 `bi` 修正为 `b`。
    7. **剥离零宽不可见符与转换公式空格**：Pandoc 将 `\!` 转为 `U+200B`，经 VisualTeX 转 MathType MTEF 会变黑菱形问号 `◆`（且 PDF 文本层扫不出）；必须剥离 `U+200B`/`U+2061`/`U+2062`，并将 `\qquad`/`\ `（`U+2001`/`U+2005`）转为 `<m:nor/>` + `xml:space="preserve"` 空格。

### 4. 引用文献超链接（对齐 AM 2026 规范）
- Response Letter 中括号引用的文献（包括 `Ref. [N]`、`Refs. [N, M]` 以及新补引的 `(Author et al., Journal Vol, Page, Year)`）一律插入 Word 原生可点击 `<w:hyperlink>`（蓝字 `#0070C0` + 单下划线，保留期刊名斜体），指向**经实测核验的真实 DOI (`https://doi.org/...`) 或官方页面 URL**（严禁凭记忆编造 DOI）。
- 源 `.md` 可直接写标准 Markdown 链接 `[文本](https://doi.org/...)`，或在 `.md` 冻结不改时通过 `-ref_links <path.json>` 注入（JSON 含 `ref_numbers` 与 `citations` 两张映射表）；多条 DOI 并列（≥2–3 条）易在两端对齐下撑出大空隙时，改用短引文 Markdown 超链接（如 `([*Nat. Commun.* 2025](https://doi.org/...); [*Acta Mater.* 2026](https://doi.org/...))`）。
- **样式统一防丢失**：全文所有 DOI/URL 超链接——包括原生 `<w:hyperlink>` 与经 Word 审阅/手工编辑转成的 `HYPERLINK` 域代码（`w:fldChar`/`w:instrText`）——其可见文本 run 必须统一赋 **`#0070C0` 蓝字 + 单下划线**，防止编辑括号或增删字符时丢失样式（由 `check_word_rl.py` 自动校验 `bad_hyperlink_styles == 0`）。

### 5. 插图缩放、体积控制与分页防拆
- 全部插图采用内联模式（`wp:inline`）、水平居中、单倍行距（绝不设 `exact`），图片段强制 `keep_with_next = True` 绑定紧随的 `Heading 3` 图注；多行审稿人引文内的 `<br>` 拆成独立段落。
- 等比缩放：宽多面板图（宽高比 `>= 1.15`）铺至 `14.5 cm`，方图/纵长图按比例收窄至 `10.5–14.5 cm` 且单图高度封顶 `18.8 cm`。
- **默认控体积重采样（成品 ≤5 MB，常规 ~3 MB）**：按插图在 Word 中的实际印刷宽度 × **`300 dpi`** 做 Lanczos 重采样，默认以 **4:4:4 JPEG（`subsampling=0`, `quality=85`, `optimize=True`）**嵌入（防 4:2:0 色度下采样糊掉细彩线与坐标轴；不改动原图 PNG）。需无损归档时传 `-img_codec png`（或 `-img_dpi 0` 保留原分辨率）。
- **已转 MathType OLE 终稿的补压与双视图审阅合稿（单一只读导师基线 + 零损保留 OLE 与批注）**：
  - 严禁对已含 MathType 7 OLE / 导师修订 / 批注的 `.docx` 重导全稿后再用 Word「比较文档」合稿（VisualTeX 重建 OLE 二进制会导致全部公式被标成删改）。
  - **三项硬红线与防漏批注流程**：① Word 修订元数据 `w:author` 默认必须为真实作者名 **`Jun Pei`**（严禁写 `AI-Rev`、`ai_dev`、`Claude` 等 AI 名义）；② **区分本轮 vs 历史轮次批注**：本轮导师/合作者原稿批注严禁删除（`comments.xml` 与 `<w:commentReference>` 只增不减，脚本内置守恒校验），更早历史轮次已闭环的陈旧批注可经确认按需清理；③ **严禁硬编码历史记忆字符串**：修订脚本必须以当前磁盘权威 `.md` 为真源并跑 `check_word_rl.py -md <file.md>` 段落纯文本对账，改 `.md` 前先核查最新 `*_tracked.docx` 是否有导师新批注，遇 `~$*.docx` 锁文件先请用户保存关闭 Word。
  - **SI 分区混合公式与零损嵌回**：含宽表或超宽公式节的 SI 保留原生 OMML（防 MathType OLE 撑爆表列），仅将常规公式节拆分送 VisualTeX 转 OLE 后 1:1 嵌回洁净底稿（避免中文 Word 全文重存时重命名样式 ID、剥离图注加粗或污染空格高亮）；修订合稿遇块级改写走「白底删旧 + 插新」并清理整句残余黄底与 `<w:del>` 内高亮。
  - **三步双视图工作流（区分日常自审与发导师返稿，避免多层废稿删除线堆积）**：
    1. **收稿审计与锁定只读导师基线**：收到导师/合作者返稿后，先用 `scripts/audit_word_diff.py -input <返稿.docx> -baseline <发出稿.docx>` 捕获**未开审阅的静默改动**、全量修订与批注、断色 `HYPERLINK` 域及残留占位符，同步回权威 `.md`；再用 `scripts/apply_word_track_changes.py -mode make_baseline -accept_authors "<导师名>"` 接受导师修订并**完整保留其全部批注**，锁存只读基线 `*_baseline_after_advisor.docx`。
    2. **视图 A — 日常自审版（`-mode self_review`，增量视图）**：以**上轮 PJ 已拍板（可随时在 Word 中点接受满意改动）的 `.docx`** 为输入，经 `scripts/diff_md_to_word_edits.py` 对齐生成 `edits.json`（复核 `_manual_review` 后）注入修订：`w:author="Jun Pei"` + 临时紫字 `#7030A0` 标明本轮新增，每轮只看少量净增量。
    3. **视图 B — 发导师返稿版（`-mode for_advisor`，全量净变化视图）**：定稿准备发给导师时，以只读基线 **`*_baseline_after_advisor.docx`** 为输入，经 `diff_md_to_word_edits.py -mode for_advisor` → `apply_word_track_changes.py -mode for_advisor` 一次性注入「基线 → 定稿 `.md`」的净变化（自动跳过中间推敲废稿、`-insert_color inherit` **零紫字**、`w:author="Jun Pei"`、完整保留导师原始批注与全部 OLE）；若需从自审稿原地洗色，可用 `-strip_color 7030A0`（自动保护 `#0070C0` 蓝链接与 `#FF0000` RL 收口红线）。
  - `scripts/apply_word_track_changes.py` 支持 `replace`、`insert_hyperlinks`、`delete_fields`、`underline`、`delete_paragraphs`、`clear_highlight`、`replace_images` 七类声明式操作，内置外层 `<w:ins>` 拆分、`CT_RPr`/`CT_Settings` 严格 XSD 排序、Word 锁文件（`~$*.docx`）检测（`-fallback_on_lock`）及 OLE/批注守恒校验。
  - 仅在需要**新增复杂数学公式**时才走 `md2word_*.py` + VisualTeX 重建；若只做 1–2 句无审阅痕迹的纯文本微调，可直接用 `officecli` 原位替换；补压插图严禁对已降采样图二次重压。

## 标准转换、VisualTeX 批量转 MathType 与验收命令

```bash
# 1a. 回复信（Response Letter）：24.0 pt 固定行距 + 三级导航大纲 + DOI 超链接 + 300 dpi 4:4:4 JPEG
python <本 skill 目录>/scripts/md2word_rl.py \
  -input path/to/Response_Letter.md \
  -output path/to/Response_Letter.docx \
  -skip_cover \
  -include_items R1Q1,R1Q2,R1Q5,R2Q1,R2Q2,R3Q1,R4Q1 \
  -blank_closing_tail \
  -line_spacing_pt 24.0 \
  -img_dpi 300 -img_codec jpeg -img_quality 85 \
  -ref_links path/to/ref_links.json

# 1b. 论文正文（Manuscript）：21.0 pt 紧凑固定行距 + AM 2026 黄底高亮 + 关键节点分页 + 300 dpi 4:4:4 JPEG
python <本 skill 目录>/scripts/md2word_manuscript.py \
  -input path/to/manuscript.md \
  -output path/to/manuscript_revised.docx \
  -highlight_mode yellow -line_spacing_pt 21.0 \
  -img_dpi 300 -img_codec jpeg -img_quality 85

# 1c. 返修信（Cover Letter）：校徽页眉单倍防裁 + 第 2 页起 List of Changes
python <本 skill 目录>/scripts/md2word_coverletter.py \
  -input path/to/Cover_Letter.md \
  -output path/to/Cover_Letter.docx \
  -template_docx path/to/initial_cover_letter.docx

# 2. OOXML 自动硬校验（含固定行距样式、插图防裁切、H1/H2/H3、超链接解析、0 幽灵域/双空格/rPrChange、可选 -md 权威源对账）
python <本 skill 目录>/scripts/check_word_rl.py -input path/to/Response_Letter.docx -md path/to/Response_Letter.md

# 3. （Windows 发导师审阅含公式 Word 默认约定）OMML 硬校验通过后直接留备份并拉起 VisualTeX 批转，请用户点「是」确认（不再停在 OMML 多问一轮）：
powershell -NoProfile -File <本 skill 目录>/scripts/open_word_visualtex.ps1 -DocxPath path/to/Response_Letter.docx -Convert

# 4. （VisualTeX 转换后）对比 OMML 备份校验四维度格式并自动补回误剥离的 Heading 3 图注加粗 + 导出 PDF 渲染目检
python <本 skill 目录>/scripts/check_word_rl.py -input path/to/Response_Letter.docx \
  -omml_backup path/to/Response_Letter_omml.docx -fix_visualtex_bold -export_pdf_dir /tmp/word_preview

# 5. （已有 MathType OLE / 导师返稿）审计静默改动 → 锁定只读导师基线 → 双视图（自审 / 发导师）原地合稿
# 5a. 收稿审计（抓未开审阅静默改动、批注、断色链接、占位符）
python <本 skill 目录>/scripts/audit_word_diff.py \
  -input path/to/returned_from_advisor.docx -baseline path/to/sent_to_advisor.docx

# 5b. 接受导师修订并保留全部批注，生成只读基线（整个返修期不动）
python <本 skill 目录>/scripts/apply_word_track_changes.py \
  -input path/to/returned_from_advisor.docx -output path/to/baseline_after_advisor.docx \
  -mode make_baseline -accept_authors "Yang Gao"

# 5c. MD 自动对齐生成 edits.json 草稿（传上轮稿 + self_review 出自审增量；传只读基线 + for_advisor 出发导师净变化）
python <本 skill 目录>/scripts/diff_md_to_word_edits.py \
  -docx path/to/baseline_after_advisor.docx -md path/to/Response_Letter.md \
  -output path/to/edits.json -mode for_advisor

# 5d. 按声明式 JSON 原地注入原生 Word 审阅修订（默认 author="Jun Pei"；for_advisor 零紫字，self_review 紫字标新）
python <本 skill 目录>/scripts/apply_word_track_changes.py \
  -input path/to/baseline_after_advisor.docx -output path/to/Response_Letter_for_advisor.docx \
  -edits path/to/edits.json -mode for_advisor
```

## 交付前自检

- [ ] `check_word_rl.py` 全项通过：`w:position = 0`、`unicode_subsup = 0`、`latex_remnants = 0`、`bad_omml_nor_sty = 0`、`inline_stacked_frac = 0`、`display_eq_exact_clip = 0`、`ole_exact_clip = 0`、`soft_br_in_justify = 0`、`styles_exact_ok = True`、`images_exact_clip = 0`、`missing_keep_next = 0`、`H1/H2/H3` 完整、`h2_missing_pagebreak = 0`、`bad_hyperlinks = 0`、`bad_hyperlink_styles = 0`、`ghost_hyperlink_fields = 0`、`accept_all_double_spaces = 0`、`del_highlight = 0`、`rpr_change = 0`、`red_whitespace_paras = 0`（传 `-md` 时与权威 `.md` 段落纯文本 0 偏差）。
- [ ] （本机装有 `officecli` 时）`officecli validate <file.docx>` 报 0 errors；审阅合稿确认 `w:author` 均为真实作者（如 `Jun Pei`，无 `AI-Rev`）、导师原始批注 0 丢失、发导师版 0 残留临时紫字 `#7030A0`。
- [ ] 成品 `.docx` 体积达标（常规审阅/送审 ≤5 MB，约 3 MB；无损归档按需切 `-img_codec png`），目检高密度多面板图与电镜/FFT 小字清晰无锯齿。
- [ ] 如已用 VisualTeX 转 MathType OLE：全篇 PDF 文本扫描 0 异常 `?`/黑菱形，核对含公式的 `Heading 3` 图注未被 VisualTeX 误剥离加粗（若被剥离，对照 OMML 备份按 `<w:b/>` 在 `<w:bCs/>` 前的 XSD 顺序原位补回），目检确认无斜体数字（如 `b_{30°}`/`b_{90°}`）、无行距忽宽忽窄、无分式/上划线裁切。
- [ ] Word 导航栏确认三级大纲完整可跳转：`Reviewer #N (H1) → 各条 Question (H2) → 每张 Fig./Table (H3)`；所有括号引用文献可点击打开对应 DOI。
