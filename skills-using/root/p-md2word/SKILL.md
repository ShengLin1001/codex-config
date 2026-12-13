---
name: p-md2word
description: "ALWAYS invoke BEFORE converting a Markdown Response Letter, rebuttal, or academic manuscript into a Word (.docx) document for PJ, or tuning Word typography, native subscripts/superscripts, OMML formulas, and figure layout. Do NOT generate or reformat an academic .docx from Markdown without loading this skill first. 触发：md 转 word、生成 word 版、导出 docx、审稿回复 word、response letter word、word 排版、word 上下标、p-md2word。"
---

# P MD2Word

将 PJ 的 Markdown 审稿回复信（Response Letter）或学术文稿高保真转为出版级 Word（`.docx`）。版式基线提炼自本组 *Acta Materialia* 2026 审改终稿，跨平台兼容 Windows 与 macOS Word，**严禁破坏性排版伪造（如位置偏移假上下标、Unicode 假上下标、图片与图注分页拆开）**。

## 边界

- Markdown 是内容权威源，`.docx` 是派生物；转换过程只做排版映射与局部选段过滤（如跳过 cover letter 或对未完成问题留空 `Response:`），**不擅自改写正文措辞与数据**。
- 跨平台运行（Windows + macOS）：脚本仅依赖标准库与 `python-docx` / `Pillow`（无 MathType / WMF 依赖）；在 Windows 可选经 Microsoft Word COM 导出 PDF 并转 PNG 逐页目检。

## 核心排版规范（AM 2026 基线 + 本组硬约束）

### 1. 页面、字体与行距
- **纸张与边距**：A4 纵向（`21.0 × 29.7 cm`），页边距上/下 `2.54 cm`、左/右 `3.175 cm`（可用版心宽度 `14.65 cm`）。
- **页眉与页脚**：无页眉；默认页脚居中放纯数字页码（`PAGE` 域，Times New Roman `9 pt`）。
- **全篇字体与字号**：西文（`ascii` / `hAnsi` / `cs`）统一 **`Times New Roman`**，东亚字体槽（`eastAsia`）设 `宋体`；**全篇统一 `12 pt`**（含文档标题、Reviewer 标题、审稿人原话、作者回复、图注），两端对齐（`justify`），**1.5 倍行距**，段前/段后 `0 pt`。

### 2. 内容角色样式表

| 角色 | 字体与字号 | 颜色 | 字形 / 边框 | 首行缩进 / 分页 |
|---|---|---|---|---|
| 文档总标题 | TNR `12 pt` | 黑 `#000000` | **加粗** | 无缩进，后接 1 空段 |
| `Reviewer #N` 标题 | `Heading 1` 覆写 TNR `12 pt` | 黑 `#000000` | **加粗 + 单下划线** | 无缩进，`keep_with_next=True`（除首节外默认新页起） |
| 审稿人总评 / 编号意见 | TNR `12 pt` | 深蓝 `#2F5496` | *斜体* | 无缩进，逐字保留原文与 `<br>` 折行 |
| 作者回复首段 | TNR `12 pt` | 黑 `#000000` | 仅同行 **`Response:` 加粗** | **无缩进** |
| 作者回复后续自然段 | TNR `12 pt` | 黑 `#000000` | 正体（单字母物理量斜体） | **首行缩进 2 字符（`0.85 cm` / `480 twips`）** |
| 改稿位置收尾句 | TNR `12 pt` | 纯红 **`#FF0000`** | **单下划线**（另起独立一段） | 首行缩进 `0.85 cm` |
| 拟修订正文引文块 | TNR `12 pt` | 蓝 **`#0070C0`** | 正体 + 左细蓝竖线 | 左缩进 `0.85 cm` |
| 图注（`Fig. R1.`） | TNR `12 pt` | 黑 `#000000` | **`Fig. R<N>. <首句>.` 加粗 + `(a)` `(a–c)` 子图号加粗** | 无缩进，`keep_together=True` |

- **去审阅标红原则**：Markdown 审阅草稿中用 `<span style="color:#D93025">` 标出的单轮临时 diff 红字，导出干净 Word 时**默认还原为正文黑字**（加 `-keep_diff_red` 才保留）；仅 `<u><span style="color:#D93025">...</span></u>` 独立行改稿收尾句始终输出为 `#FF0000` 红字加下划线。

### 3. 上下标、数学公式与晶面指数（最易踩坑，硬红线）
- **严禁用位置偏移假上下标**：OOXML 中**绝对禁止** `<w:position w:val="..."/>`（上下移偏移）；必须全部使用 Word 原生 **`<w:vertAlign w:val="superscript"/>` / `<w:vertAlign w:val="subscript"/>`**（`run.font.superscript = True` / `run.font.subscript = True`）。
- **严禁 Unicode 假上下标字符**：禁止输出 `²³⁴⁵⁶⁷⁸⁹⁰¹⁻⁺₀₁₂₃₄₅₆₇₈₉` 等预组合上下标字符（`°` 度符号与 `Å` U+00C5 正常保留）。
- **单层 vs 复合公式分流**：
  - 单层上下标与常规变量（如 $a_\parallel$、$a_{\parallel,1}$、$\varepsilon_{xx}$、$\varepsilon_\perp$、$\Delta\varepsilon_\parallel(\mathbf{r})$、$\Delta F^{\mathrm{H-F}}$、$\gamma_{\mathrm{usf}}$、$\mathbf{b}_{30^\circ}$、$\mathrm{mJ/m}^2$、$\mathrm{nm}^{-1}$、$b^3$）：全部用 **TNR + 原生 `w:vertAlign`**，行距最平稳自然。
  - **同时带上下标**（$\Delta E_0^{\mathrm{H-F}}$、$\Delta a_0^{\mathrm{H-F}}$、$d_i^{\min}$）、**分式**（$\frac{a}{6}$）以及**带负号上划线的晶面/晶向指数**（$\{10\bar{1}0\}$、$\{2\bar{2}0\}$、$[1\bar{1}0]$、$[11\bar{2}]$、$[\bar{2}11]$、$\langle 11\bar{2}\rangle$）：统一用 **Word 原生 OMML `<m:oMath>`**（`<m:sSubSup>`、`<m:f>`、`<m:bar>` + `Cambria Math 12 pt`），确保上下标垂直对齐、上划线精准居中在数字正上方、Windows/macOS Word 均可原生双击编辑。

### 4. 插图与分页防拆
- 全部插图采用内联模式（`wp:inline`，零浮动锚点）、水平居中，图片段**强制设置 `keep_with_next = True`** 绑定紧随图注，避免图与图注跨页分离。
- 等比缩放：宽多面板图（宽高比 `>= 1.15`）铺至 `14.5 cm`（~99% 版心），方图/纵长图按比例收窄至 `10.5–14.5 cm` 且单图高度封顶 `19.0 cm`，保证任何图与图注均能落在单页内。

## 标准转换与验收命令

```bash
# 1. 转换整份或精选部分 Response Letter（-include_items 之外的问题保留 Question 原文且 Response 留空）
python <本 skill 目录>/scripts/md2word_rl.py \
  -input path/to/Response_Letter.md \
  -output path/to/Response_Letter.docx \
  -skip_cover \
  -include_items R1Q1,R1Q2,R1Q5,R2Q1,R2Q2,R3Q1,R4Q1

# 2. OOXML 自动硬校验（0 <w:position>、0 Unicode 上下标、0 未解析 LaTeX、图片 keepNext 全覆盖）
python <本 skill 目录>/scripts/check_word_rl.py -input path/to/Response_Letter.docx

# 3. （Windows 可选）经 Word COM 转 PDF 并逐页渲染 PNG 视觉验收
python <本 skill 目录>/scripts/check_word_rl.py -input path/to/Response_Letter.docx -export_pdf_dir /tmp/word_preview
```

## 交付前自检

- [ ] `check_word_rl.py` 全部通过：`w:position = 0`、`unicode_subsup = 0`、`latex_remnants = 0`、`missing_keep_next = 0`。
- [ ] （本机装有 `officecli` 时）`officecli validate <file.docx>` 报 0 errors。
- [ ] 所有保留 Question 但未写 Response 的条目均正确留出空白 `Response:` 段落，无残留旧图或旧文字。
- [ ] 导出 PDF/PNG 目检确认：上下标为原生清晰字号、晶面指数上划线居中、图与图注不分页拆开、审稿人深蓝斜体与红字下划线收尾句风格一致。
