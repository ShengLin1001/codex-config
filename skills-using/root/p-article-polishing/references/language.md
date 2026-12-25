# 学术表达库（Language & Precision）

**先定科学含义与逻辑，再核对边界。**`何时使用` 列区分近义表达的证据等级与适用范围；目标稿既有写法高于本表。

## 1. 背景、空白与本文路线

| 功能 | 可选表达 | 适用边界 |
|---|---|---|
| 长期主题 / 难题 | `X has long been a central topic in Y.` / `Achieving X remains an ongoing challenge.` | 有长期文献支撑 / 强调目标困难 |
| 已有 A，未知 B | `X has been widely studied; however, little is known about Y.` | 建立明确的已知—未知对照 |
| 机理 / 实验缺失 | `The mechanism governing X remains insufficiently investigated.` / `Experimental evidence for X remains missing.` | 现象已有而缺机理 / 缺直接实验 |
| 具体待答问题 | `Whether X controls Y remains unresolved.` / `How X controls Y remains to be determined.` | 本文可直接回答的问题 |
| 报告 / 方法 / 发现 | `Here, we report on X.` / `Here, we use A and B to investigate X.` / `Here, through X, we show that Y.` | `report` 最中性，`show` 直给发现，`elucidate` 仅用于真解释机理 |

## 2. 方法、定量结果与证据动词

| 功能 | 可选表达 | 适用边界 |
|---|---|---|
| 计算 / 实验框架 | `Calculations were performed within X, as implemented in Y, using Z.` / `We used X to probe Y.` | 主体明确，不堆无关参数与内部脚本 |
| 统一口径 / 吻合 | `Unless otherwise specified, all results refer to X.` / `Predictions agree with simulations within [diff] under [cond].` | 吻合需给比较量、条件与差值 |
| 范围 / 极值 / 倍数 | `X increases/decreases from A to B under C.` / `X is A times as large as Y.` / `X exceeds Y by A%.` | 可直接核对，不用含糊 `times higher than` |
| 并列对应 | `A and B correspond to X and Y, respectively.` | 两列项目数量与顺序严格 1:1 |
| 证据动词强度 | `show`（直接呈现）< `indicate`（受限解释）/ `suggest`（模型依赖）< `confirm`（独立验证）< `demonstrate`（多项证据） | 不用 `prove` 作默认动词 |

## 3. 比较、因果、边界与连接词

| 功能 | 可选表达 | 适用边界 |
|---|---|---|
| 同句 / 句间对照 | `X increases, whereas Y remains unchanged.` / `In contrast, X ...` / `Compared with X, Y exhibits Z.` | 比较维度一致；非时间对照用 `whereas` 优于 `while` |
| 排除外因 / 跨体系 | `X also occurs in the defect-free model under [cond] (Fig. N).` / `X exhibits smaller Y than Z, consistent with ...` | 同批相对趋势优先，不展开绝对校准偏移或无参照应变断言 |
| 因果与相关 | `X stems from Y.`（机理链）/ `X is attributed to Y.` / `X facilitates/hinders Y.` / `is associated with`（仅同步变化） | 不可由同步变化直跳因果 |
| 不确定与 0 K 边界 | `X is likely to Y.` / `X cannot be explained by Y alone.` / `The reported [qty] is evaluated at 0 K.` | 未实测外推用 `expected` / `could also be applied`（不用 `could be obtained`） |
| 连接词与意义 | `However,` / `Specifically,` / `Indeed,` / `Overall,` / `This study provides insight into X.` | 同段不堆同功能连接词；摘要结论仅留 1 句有边界意义 |

## 4. 精准学术用词（通用防踩坑）

- **晶体相态词性**：结构缩写（`FCC`、`HCP`、`BCC` 等）仅作定语修饰（`FCC metals`、`FCC-HCP transition`），指代相本身写 `the HCP phase`，不自造 `FCC-stable` 类复合词。
- **高频精准替换**：
  - 晶格参数写 `lattice constant`（少用含糊 `spacing/parameter`）；平均值用 `average`（引审稿人原问除外用 `mean`）。
  - 面内应变统一 `tension / compression`（不用 `contraction`；`expansion` 仅用于离面泊松膨胀）。
  - 空间场图用 `distributions`（不用 `map/maps`）；离散差用 `variation / difference`（不用 `spread`）；应力弛豫用 `relax`（不用 `vanish`）；倍数用 `times`（不用 `fold`）。
  - 上下文回指用 `aforementioned` / `in this Section` / `Eq. (X)`（不用 `above / below`）；局部电镜放大写 `zoomed-in`（不用 `enlarged / magnified`）；数量追问用 `one`（不用泛指 `a`）。
  - 无统计检验不用 `significantly`（改 `clearly`）；不用 `Together with`（改 `Combined with`）；局部选区写 `region`（不用 `domain`）；用 `contribution(s)` 替 `input(s)`、`axes` 替 `frame`、`quantity/value` 替 `metric`；避冗余 `bulk`、`datasets`、`side-by-side`、`uniform`（未证实均匀性时），避用 `functional / function` 泛指性能（DFT 泛函、`as a function of`、`CTF` 除外）。
- **空泛套话禁区**：删去 `tailoring the properties`、`deepen the mechanistic understanding and provide theoretical guidance`、`expanded discussions` 等空洞收尾或总结语。
- **晶体学介词与符号格式**：晶面用 `in/within/on the {hkl} plane`、晶向用 `along the <uvw> direction`（禁 `along the {hkl} plane`）；负阈值增减必写 `magnitude`；句首状语后加逗号；数学环境含连字符或空格英文用 `\text{}`（不用 `\mathrm{}`）。

## 5. 不掺模型腔与标点纪律

**按词形严格禁用（不外扩同根词，如句首 `Additionally` 禁而 `in addition`/`additional` 可用，`accurately` 禁而 `accurate`/`accuracy` 可用）**：

- 动词：`delve, underscore, showcase, leverage, harness, foster, bolster, catalyze, unearth, illuminate, navigate, scrutinize, transcend, boast, embark, grapple, juxtapose, encompass, emphasize`
- 形容词/副词：`intricate, meticulous, pivotal, nuanced, multifaceted, groundbreaking, innovative, transformative, invaluable, commendable, renowned, exhaustive, actionable`; `additionally, notably, seamlessly, profoundly, strategically, thoughtfully, undoubtedly, accurately`
- 名词/短语：`realm, tapestry, testament, journey, milestone, ecosystem, prowess, essence, intricacy, utilization`; `shed light on, deep dive, game changer, vital role, knowledge gap`
- 灰名单（仅缺确切技术所指时禁用）：`align, complex, surpass, unveil, necessitate, noteworthy, versatile, deeper, advancement`（`aligned lattice`、`energy landscape` 等技术实指正常使用）
- **标点与口语**：优先逗号和句号，少用分号；**禁破折号**（`—`、`–`）插入解释（连字符构词 `low-SFE`、`FCC- and HCP-` 保留）；**句中不用冒号**引出解释或列举（标题、图注编号、比值、公式除外）；括号只放缩写定义、短符号或图式落点；避口语 `Even so`、`Still,`（改 `Nevertheless` / `However`）、`dip`、`separation`（能量差改 `difference` / `gap`）。
