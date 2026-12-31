---
name: p-plot-figure
description: "ALWAYS invoke BEFORE writing or editing any matplotlib plotting code for PJ, including small tweaks to an existing figure. Do NOT write plotting code without loading this skill first. 触发：画图、出图、matplotlib、DOS/能带、收敛/NEB/拉伸/能量分解曲线、colorbar、断轴、多子图版式、给已有图加箭头/色带/编号/文字标注、在 mymetal/universal/plot 下新增绘图函数。配合 p-code-style 使用。"
---

# P Plot Figure

给 PJ 画 matplotlib 图时，**初版就按下面写**。风格从 `mymetal/universal/plot`
（`general.py` / `plot.py` / `workflow.py` 等）提炼，目标是"出版级、跨图一致、开箱即用"。
工程与命名习惯继承 `p-code-style`（`path_*` / `l` 前缀 / `dict_*` / 注释写为什么 / 声称完成前真验证），本文只补绘图专属约束。

## 最常见的返工点（别犯）

裸 `plt.subplots()` 从零调样式 · 手动散设 fontsize/linewidth 而不用统一入口 ·
覆盖默认字号/线宽/画布尺寸却无数据或版式理由 · 画完图例不 `general_modify_legend` ·
导出叠 `fig.tight_layout()` 破坏绝对版式 · 用 `plt.savefig` 而漏 `bbox_inches='tight'` 致标注被裁 ·
把绘图逻辑写进 `mymetal/post`（应只备数据）· 自己重写已有的 `add_* / general_* / generate_*` 助手。

## 起手式：两个标准入口，二选一

1. **`my_plot()`** —— 直接拿到已配好样式的 `fig, ax`，最常用：
   ```python
   from mymetal.universal.plot.plot import my_plot
   from mymetal.universal.plot.general import general_modify_legend

   fig, ax = my_plot()                       # 单图
   fig, axes = my_plot(fig_subp=[2, 3], fig_sharex=False)  # 多子图，axes 可 .flatten()
   ax.plot(lx, ly, marker='o', label='...')
   ax.set_xlabel('...'); ax.set_ylabel('...')
   general_modify_legend(ax.legend())        # 画完图例必须再 modify
   fig.savefig(path_out, bbox_inches='tight')
   ```
2. **`general_set_all_rcParams()`** —— 只改全局 rcParams，自己 `plt.subplots()`；
   返回一个 `_general_modify_legend` 闭包，画完图例用它。两者效果基本等价，`my_plot` 更省事。
   ```python
   from mymetal.universal.plot.general import general_set_all_rcParams
   lg = general_set_all_rcParams(figure_subp=(2, 2))
   fig, axes = plt.subplots(2, 2)
   ...
   lg(ax.legend())
   ```

**不要**从裸 `plt.subplots()` 手调样式重造这套默认值。

## 多子图：共享轴才压间距，否则保持默认

默认 `wspace/hspace` 是给"每个子图都带 xlabel/ylabel"留的空间。分两种情况：

- **正常多子图**（每个子图都有各自 xlabel、ylabel，不共享轴）→ **保持默认值**，别动间距，
  直接 `fig.savefig(path_out, bbox_inches='tight')`。
- **共享 x/y 轴**（`fig_sharex=True` 等，只在边缘子图标一次 xlabel/ylabel）→ 中间那些 label 和刻度被省掉，
  默认间距会留下大片空白。此时**在 `my_plot()` 之后**用 `plt.subplots_adjust` 把对应方向间距调小，
  再用 tight 兜底自动裁掉多余白边：
  ```python
  fig, axes = my_plot(fig_subp=[3, 1], fig_sharex=True)   # 竖排共享 x 轴
  # ... 各 ax 绘图，只有最下面的 ax 设 xlabel ...
  fig.subplots_adjust(hspace=0.05)     # 共享 x → 压缩行间距（共享 y 则压 wspace）
  fig.savefig(path_out, bbox_inches='tight')   # tight 尺寸兜底，裁掉多余空白
  ```
  只调实际共享的那个方向（共享 x 压 `hspace`、共享 y 压 `wspace`）；`bbox_inches='tight'` 是必须的兜底。

## 默认风格（有数据/版式理由才覆盖）

这些默认值已在入口函数里定死，"跨图一致"靠的就是它们，别随手改：

- **画布**：单图 `one_fig_wh=[10.72, 8.205]` 英寸；坐标区 `axes_width=7.31 × axes_height=5.89`；
  `left=1.918`、`top=0.9517`；子图间距 `wspace=3.41 / hspace=2.315`（英寸）。多子图用 `fig_subp=[rows, cols]`，画布按行列自动放大。
- **字体**：Arial，`fontsize=28`；label `labelpad=15`；`my_plot` 不能在画图前 set xlim/ylim（还没画）。
- **线与点**：`linewidth=3`、`markersize=20`、`markeredgewidth=3`、`markerfacecolor='white'`、实线 `-`。
- **刻度**：`direction='in'`，开次刻度（每格 2 分）；主刻度 `length=8 width=3 pad=10`，次刻度 `length=4 width=3`；默认关顶/右刻度；**横纵轴主刻度数均 ≤ 7**（硬标准，用 `MaxNLocator(nbins=5)` 或 `MultipleLocator` 控制，防止拥挤）。
- **网格**：默认关（`grid=False` / `axes_grid=False`）；仅确需辅助读数时显式开启（灰色 `--`、`linewidth=2`）。
- **图例**：`loc='upper right'`、`fontsize=24`、`borderpad=0`、`labelspacing/columnspacing=0.5`；
  画完**必须** `general_modify_legend(legend)`（方框 Square、`pad=0.5`、边线 `2.5` 黑、白底、不透明）。
- **数学字体**：`mathtext` custom + Arial，默认斜体 `it`。
- **保存**：`dpi=300`、`transparent=False`、白底、默认 `png`。

## 导出：bbox_inches='tight'，别叠 tight_layout

- 一律 `fig.savefig(path_out, bbox_inches='tight')`：保证超出坐标区的标注/图例/长标签**仍能完整显示**。
- **不要**再调 `fig.tight_layout()`——它会推翻 `general_subplots_adjust` 精算的绝对英寸版式；两者互斥。
- 导出参数（`if_save` / `savefile`）做成函数入参，别把路径写死在函数体里。

## 文件边界（放对地方）

- **工作流后处理出图**（收敛、NEB、拉伸、能量分解、benchmark…）→ `mymetal/universal/plot/workflow.py`，
  函数名 `my_plot_<workflow>`，返回 `(fig, ax/axes)`，用 `if_save/savefile` 控制落盘。
- **某一主题**绘图函数 → 在 `universal/plot/` 下新建主题文件（参考 `energy.py`、`atominfo.py`、`n2p2.py`），
  模块 docstring 开头列 `Functions:`。
- **通用样式/修饰/标注助手** → `general.py`；**画布创建器**（`my_plot*`）→ `plot.py`。
- `mymetal/post/<name>.py` **只准备数据并调用绘图函数**，不写 matplotlib 细节。

## 复用现成助手（别重写）

先查 `general.py` / `plot.py`，常用：

- 画布：`my_plot`（标准）、`my_plot_colorbar`（带 colorbar）、`my_plot_brokenaxed`（断轴）、`my_plot_modify_ploted_figure`（改造已画好的图）。
- 图例：`general_modify_legend`。轴/刻度/边距：`general_axes`、`general_margin_bin`。
- 线与色：`general_modify_line`、`generate_gradient_colors`（渐变/cmap 采色）、`general_add_vlines_hlines`。
- 标注：`add_arrow`、`add_color_band`、`add_circle_number`、`general_adjust_text`（自动避让防重叠）。
- 命名规律：画布/工作流 `my_plot_*`、样式修饰 `general_*`、标注 `add_*`、采色 `generate_*`、自省 `get_*/check_*`。

## 出版级美观与去 AI 痕迹（硬标准）

- **主刻度 ≤ 7**：每幅子图的 x 轴与 y 轴主刻度数均不超过 7 个，保持视觉通透。
- **严禁无要求在图内堆砌箭头与批注文本框（去 AI 风，硬标准）**：除非用户明确要求，严禁在数据图或结构图内随意添加带箭头的彩色说明框、口号式结论标签或牵引线——这类“AI 风”标注严重拉低学术出版质感。数据解释与结论一律交由坐标轴、标准图例与正文/图注承担；图内仅允许保留必要的阈值参考线数值或极简点旁名称。
- **严禁底部灰色小字脚注、有色标尺底框与无数据装饰**：不往图外底部塞解释性灰色说明文字（参数与口径放图注，不放图内）；不在图上叠画无对应数据的装饰框（如未给出局部数据的虚线裁边框），也不把同一连续曲线无物理意义地拆成深浅两段；显微/热图比例尺**不加半透明灰/黑/白矩形底框**，文字与标尺线中心严格对齐，高反差或亮底图像统一采用**纯黑外描边白字 + 黑衬边白条**（matplotlib 用 `patheffects.Stroke`，PPT 用底层 `<a:ln>` 描边与顶层纯白双层原生矢量文本框 + 底层微扩黑矩形）兼顾清爽与可读性；图像角部插图（如 FFT 或局部放大）仅保留关键标定与无底框标尺，标注就近放置、不画多余牵引线；复杂几何/机理讨论前先配直观结构示意图。
- **每个数据子图都必须保留独立图例（硬标准）**：多子图曲线/柱状图中，**不得为了省空间只在第一个子图放图例而省略其余子图的图例**；每个数据子图均应自带清爽、不遮挡数据的单框图例。图内有大片空白时图例应舒展内移（勿死板紧贴边角）；保留完整物理量前缀（如 `$a_{\parallel,1} = 2.40\text{ \AA}$`、`2nd-order model`，不随意省略变量名或塞多余括号应变）；曲线图例不塞 `(Fig. 6)`/`(min)` 等冗余出处或修饰括号，结论更新后删去被替代的旧灰虚线，单工况图的固定条件写入图注而不放在图内；严守 `my_plot()` 默认大空心 marker（`markersize=20, markerfacecolor='white'`），不擅自改小或改实心。
- **子图 title 去冗余、不加粗且字号对齐坐标轴（硬标准）**：**无信息增量的子图顶部 title 一律删除**（仅保留左上外侧小写面板字母 `a, b...`，轴标签去掉 `Simulated` 等冗余前缀）；确需保留子图标题时，无论在 matplotlib 还是 PPT 拼版中一律常规体（**`bold=False` / `fontweight='normal'`**）、字号按画面实际缩放比例与坐标轴标签基本一致且极简（如 `FCC Au`、`HCP Cu`），加载模式等坐标语义写入轴标签并首字母大写（如 `Equal-biaxial in-plane lattice constant` / `Uniaxial in-plane lattice constant`）。不堆叠花哨带箭头的说明框、不给普通曲线图铺花哨背景底色。
- **论文与回复信正式多子图一律用 PPT 拼版导出（硬标准）**：凡用于论文正文或审稿回复信的多子图大图，一律先用 `matplotlib` 导出各自干净高分辨率单图（无网格、无外编号、主刻度 ≤ 7、每图自带图例），再通过 PPT（`.pptx`）精确对齐拼版（无括号小写左上外侧编号 `a, b, c...`、统一字体与标注可编辑；多面板几何示意图用 PPT 原生矢量绘制且同类边框色与箭头线宽跨面板 100% 一致）并高清导出 300 dpi 纯白底 PNG，方便作者后续直接微调（纯脚本诊断/工作流多子图仍用上方 `my_plot(fig_subp=...)`）。
- **多面板图像与实验–模拟对照规范（去堆砌、控量目检）**：多构型或多条件图像面板内部严禁堆砌参数与定量指标文字（定量指标拆入独立数据面板）；面板顶部标题保持极简纯名称常规体（去代码缩写，不加 `(Sim.)` / `(Exp. / Sim.)` 括号，具体条件入图注）；实验与模拟同图对照优先按 1:1 真实物理尺度拼接（实验侧不施加人为失真，仅刚体对齐），在图内角部以统一黑描边简洁标签（如 `Exp.` / `Sim.`，图注首次展开）区分；模拟对比优先锁定实际实验条件，不硬铺易引额外质疑的多余扫描面板或低置信度外部位图参考线，向用户目检交付单行精简对照而非整张高维参数网格。

## 交付前自检

- [ ] **必跑确定性图检**：运行 `python scripts/check_figure_qa.py -png <out.png>`（PPTX 拼版附 `-pptx <src.pptx>`，实空间实验–模拟对照附 `-check_polarity`），核查白底纯度、DPI ≥ 300、比例尺居中误差 `≤ 0.02 in`、非面板字母零加粗及零 `Lucida Sans Unicode`。
- [ ] 图内统计带、误差范围与参考线均由源数据 JSON/CSV 直接读取计算（严禁硬编码近似常数）；委派绘图/审图 subagent 时已显式透传本 skill 与项目图件规则，回收后已跑图检。
- [ ] 用了 `my_plot()` 或 `general_set_all_rcParams()`，没从裸 `subplots` 手调样式；默认无网格、保留默认大空心 marker；已显式覆写或清空 `xlabel`/`ylabel`，无默认占位符 `X-axis Label`/`Y-axis Label` 残留。
- [ ] 横纵轴主刻度数均 ≤ 7；子图 title 不加粗且字号与坐标轴字体相近（无括号后缀）；无图底灰色小字、无标尺底色框、无无数据装饰框或无义深浅分段、无多余牵引线、无冗余箭头框或花哨底色；多面板图像无内嵌指标字与怪缩写；无底框比例尺（亮底配黑外描边）文字与标尺线中心严格对齐。
- [ ] 每个数据子图均有独立清爽图例（空白区舒展内移、完整物理量前缀）。
- [ ] 论文/回复信正式多子图均保留对应可编辑 `.pptx` 源文件并经 300 dpi 纯白底无灰边导出；在工作目录出新版后，已同步覆盖稿件正式图目录（如 `<version>/figure/`）并核验时间戳与像素尺寸。
- [ ] 凡含角度/取向记号（如 $\mathbf{b}_{30^\circ}/\mathbf{b}_{90^\circ}$、倾角、滑移方向）的示意图，已在图内显式标出参考方向轴（如单轴加载方向 $x$）。
- [ ] 没有无理由地覆盖默认字号/线宽/画布尺寸。
- [ ] 每个 `ax.legend()` 后都跟了 `general_modify_legend`（或闭包 `lg`）。
- [ ] 导出用 `fig.savefig(..., bbox_inches='tight')`，没有叠 `fig.tight_layout()`。
- [ ] 多子图：共享轴才 `subplots_adjust` 压对应方向间距，普通多子图保持默认间距。
- [ ] 绘图函数放对文件（workflow.py / 主题文件 / general.py / plot.py），`post` 只备数据。
- [ ] 先找了现成 `add_*/general_*/generate_*` 助手，没重复造轮子。
- [ ] `if_save/savefile` 做成入参；函数返回 `(fig, ax)`；声称"图已出"前真跑过。
