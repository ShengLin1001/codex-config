---
name: p-md2word
description: "ALWAYS invoke BEFORE converting a Markdown Response Letter, rebuttal, or academic manuscript into a Word (.docx) document for PJ, or tuning Word typography, native subscripts/superscripts, LaTeX/OMML formulas, Navigation Pane headings, and figure layout. Do NOT generate or reformat an academic .docx from Markdown without loading this skill first. 触发：md 转 word、生成 word 版、导出 docx、审稿回复 word、response letter word、word 排版、word 公式、word 导航栏标题、word 上下标、p-md2word。"
---

# P MD2Word

将 PJ 的 Markdown 审稿回复信（Response Letter）或学术文稿高保真转为出版级 Word（`.docx`）。版式基线提炼自本组 *Acta Materialia* 2026 审改终稿，跨平台兼容 Windows 与 macOS Word，**严禁混合手拼杂乱公式、位置偏移假上下标、Unicode 假上下标及图片与图注分页拆开**。

## 边界

- Markdown 是内容权威源，`.docx` 是派生物；转换过程只做排版映射与局部选段过滤（如跳过 cover letter、对未完成问题留空 `Response:`，或用 `-blank_closing_tail` 暂将红字改稿收尾句截断为 `…, we …`），**不改动源 `.md` 文本与数据**。
- 跨平台运行（Windows + macOS）：脚本依赖 `python-docx`、`Pillow`、`lxml` 与 `pandoc`（优先调系统 `pandoc`，否则自动回退 Python 包 `pypandoc-binary` 内置二进制，无 MathType / WMF 依赖）；在 Windows 可选经 Microsoft Word COM 导出 PDF 并转 PNG 逐页目检。

## 核心排版规范（AM 2026 基线 + 本组硬约束）

### 1. 页面、字体与行距
- **纸张与边距**：A4 纵向（`21.0 × 29.7 cm`），页边距上/下 `2.54 cm`、左/右 `3.175 cm`（可用版心宽度 `14.65 cm`）。
- **页眉与页脚**：无页眉；默认页脚居中放纯数字页码（`PAGE` 域，Times New Roman `9 pt`）。
- **全篇字体与字号**：西文（`ascii` / `hAnsi` / `cs`）统一 **`Times New Roman`**，东亚字体槽（`eastAsia`）设 `宋体`；**全篇统一 `12 pt`**（含文档标题、Reviewer 标题、审稿人原话、作者回复、图注），两端对齐（`justify`），**1.5 倍行距**，段前/段后 `0 pt`。数学公式统一由 Word 公式字体 **`Cambria Math 12 pt`** 渲染，并在 `word/settings.xml` 写入标准 `<m:mathPr>`。

### 2. 导航栏层级与内容角色样式表

| 角色 | Word 样式 / 导航层级 | 字体与字号 | 颜色 | 字形 / 边框 | 首行缩进 / 分页 |
|---|---|---|---|---|---|
| 文档总标题 | `Normal` | TNR `12 pt` | 黑 `#000000` | **加粗** | 无缩进，后接 1 空段 |
| `Reviewer #N` 标题 | **`Heading 1`**（导航 1 级） | TNR `12 pt` | 黑 `#000000` | **加粗 + 单下划线** | 无缩进，`keep_with_next=True`（除首节外默认新页起） |
| 审稿人总评 | `Normal` | TNR `12 pt` | 深蓝 `#2F5496` | *斜体* | 无缩进，逐字保留原文 |
| **每条审稿人问题（首段）** | **`Heading 2`**（导航 2 级） | TNR `12 pt` | 深蓝 `#2F5496` | *斜体*（不额外插入冗余标题行） | 无缩进，`keep_with_next=True`；多段问题的续段用 `Normal` 以免重复进导航栏 |
| 作者回复首段 | `Normal` | TNR `12 pt` | 黑 `#000000` | 仅同行 **`Response:` 加粗** | **无缩进** |
| 作者回复后续自然段 | `Normal` | TNR `12 pt` | 黑 `#000000` | 正体 | **首行缩进 2 字符（`0.85 cm` / `480 twips`）** |
| 改稿位置收尾句 | `Normal` | TNR `12 pt` | 纯红 **`#FF0000`** | **单下划线**（另起独立一段） | 首行缩进 `0.85 cm`；正文未定稿时可加 `-blank_closing_tail` 保留 `, we …` |
| 拟修订正文引文块 | `Normal` | TNR `12 pt` | 蓝 **`#0070C0`** | 正体 + 左细蓝竖线 | 左缩进 `0.85 cm` |
| 图注（`Fig. R1.`） | `Normal` | TNR `12 pt` | 黑 `#000000` | **`Fig. R<N>. <首句>.` 加粗 + `(a)` `(a–c)` 子图号加粗** | 无缩进，`keep_together=True` |

- **清理 `Heading 1/2` 主题字体**：必须覆写 `styles.xml` 中 `Heading 1/2` 定义并剥离 `asciiTheme`/`themeColor`，避免在 Word 导航栏点击或编辑标题时回退为 Calibri 大蓝字。
- **去审阅标红原则**：Markdown 审阅草稿中用 `<span style="color:#D93025">` 标出的单轮临时 diff 红字，导出干净 Word 时**默认还原为正文黑字**（加 `-keep_diff_red` 才保留）；仅 `<u><span style="color:#D93025">...</span></u>` 独立行改稿收尾句始终输出为 `#FF0000` 红字加下划线。

### 3. LaTeX 公式统一渲染与上下标硬红线（最易踩坑）
- **所有 `$...$` / `$$...$$` 统一走 Pandoc LaTeX → Word 原生 OMML（`<m:oMath>` / `<m:oMathPara>`）**：
  - **严禁把简单公式拆成普通文本、复杂公式手拼 OMML**：同一段内混用两种渲染会导致字体/字号/间距/上下标高度错乱，且普通文本无法在 Word 公式编辑器中按 LaTeX 修改。
  - **单次批处理转换**：整篇去重收集全部 LaTeX 公式后，一次调用 `pandoc -f markdown+tex_math_dollars -t docx` 生成标准 Word OMML（支持 `\sqrt`、`\frac`、`\bar`、`\mathbf`、上撇号+下标 `b'_{30^\circ}` 等全部 LaTeX 语法），在 Windows / macOS Word 中双击即可直接切到 `{ } LaTeX` 模式原生编辑。
  - **三项必做 OMML 后处理**：
    1. **修复 Pandoc OOXML schema 违规**：Pandoc 对 `\text{}` 同时输出 `<m:nor/>` 与 `<m:sty m:val="p"/>`，违反 OOXML `CT_RPR` 规范；必须删除与 `<m:nor/>` 共存的 `<m:sty>`，否则 `officecli validate` 报错。
    2. **晶面指数上划线居中**：将 Pandoc 默认的 `U+203E` 上划线替换为 Word 原生组合上划线 **`U+0304`**（`<m:accPr><m:chr m:val="̄"/>`），使 `{10\bar{1}0}`、`[1\bar{1}0]`、`\bar{a}_\parallel` 的上划线紧贴字符正上方。
    3. **统一字号颜色与正体粗体**：为每个 `<m:r>` 及 `<m:ctrlPr>` 注入 `Cambria Math 12 pt` 并继承上下文颜色/下划线（审稿人深蓝 `#2F5496`、红字收尾句 `#FF0000`）；对源码含 `\mathbf` 且不含 `\boldsymbol`/`\bm` 的公式将 Pandoc 的 `bi` 修正为 `b`（正体粗体），并预处理 `\AA` → `Å` 兼容旧版 Pandoc。
- **普通文本上下标禁区**：正文非公式文本中**绝对禁止** `<w:position>` 位置偏移假上下标与 `²³⁴⁵⁶⁷⁸⁹⁰¹⁻⁺₀₁₂₃₄₅₆₇₈₉` Unicode 假上下标，必须使用 Word 原生 `<w:vertAlign>`（`run.font.superscript/subscript = True`）。

### 4. 插图与分页防拆
- 全部插图采用内联模式（`wp:inline`，零浮动锚点）、水平居中，图片段**强制设置 `keep_with_next = True`** 绑定紧随图注，避免图与图注跨页分离；多行审稿人引文内的 `<br>` 拆成独立段落，避免两端对齐下软回车拉宽单词间距。
- 等比缩放：宽多面板图（宽高比 `>= 1.15`）铺至 `14.5 cm`（~99% 版心），方图/纵长图按比例收窄至 `10.5–14.5 cm` 且单图高度封顶 `18.8 cm`。

## 标准转换与验收命令

```bash
# 1. 转换整份或精选部分 Response Letter
#    -include_items 之外的问题保留 Question 原文（Heading 2）且 Response 留空
#    -blank_closing_tail 可在正文尚未定稿时把红字结尾句统一截断为 ", we …"（不改动源 .md）
python <本 skill 目录>/scripts/md2word_rl.py \
  -input path/to/Response_Letter.md \
  -output path/to/Response_Letter.docx \
  -skip_cover \
  -include_items R1Q1,R1Q2,R1Q5,R2Q1,R2Q2,R3Q1,R4Q1 \
  -blank_closing_tail

# 2. OOXML 自动硬校验（含 0 <w:position>、0 无效 OMML、导航栏 H1/H2 覆盖、图片 keepNext 全覆盖）
python <本 skill 目录>/scripts/check_word_rl.py -input path/to/Response_Letter.docx

# 3. （Windows 可选）经 Word COM 转 PDF 并逐页渲染 PNG 视觉验收
python <本 skill 目录>/scripts/check_word_rl.py -input path/to/Response_Letter.docx -export_pdf_dir /tmp/word_preview
```

## 交付前自检

- [ ] `check_word_rl.py` 全部通过：`w:position = 0`、`unicode_subsup = 0`、`latex_remnants = 0`、`bad_omml_nor_sty = 0`、`soft_br_in_justify = 0`、`missing_keep_next = 0`、`H1/H2 > 0`。
- [ ] （本机装有 `officecli` 时）`officecli validate <file.docx>` 报 0 errors。
- [ ] 所有保留 Question 但未写 Response 的条目均正确留出空白 `Response:` 段落且进入导航栏 2 级标题。
- [ ] 导出 PDF/PNG 目检确认：全篇公式为统一干净的 Cambria Math Word 公式（晶面指数上划线居中、`\mathbf` 正体粗体、无混合字体割裂）、图与图注不分页拆开、审稿人深蓝斜体与红字下划线收尾句风格一致。
