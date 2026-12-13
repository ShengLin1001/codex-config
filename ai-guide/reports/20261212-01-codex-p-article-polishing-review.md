# `p-article-polishing` 未提交改动审查

审查日期为 2026-12-12。范围为 `skills-using/root/p-article-polishing/` 的未提交改动，涉及 `references/corpus.md` 和 `references/language.md`。审查依据为 Git diff、[润色规则](../../skills-using/root/p-article-polishing/SKILL.md)、两份参考文件和 [Agent 指令编写规范](../../skills-using/root/p-agent-doc-writing/SKILL.md)。书目和词频按文档所载评估。

**结论**　五篇 Zotero 论文适合作为按需查询的出处索引。风格分桶位于普通润色无需读取的文件里，主要起说明作用。会直接影响选句的是 `language.md` 的使用条件，其中三处可能把作者的科学主张写强，建议合入前先修。

## P0｜修正可能改变科学主张的表达

1. **第 143 行，0 K 基准。** `will be reduced` 把有限温和应变率都写成确定会使量值降低的因素，使用条件却只要求交代计算与实验的关系。仅有 0 K 结果时，改成 `The reported [quantity] is evaluated at 0 K.`。原稿已有外推证据时，再交代量名、变化方向和证据落点，并分别写清温度与应变率的比较条件。 [表达库](../../skills-using/root/p-article-polishing/references/language.md#表达不确定性与限制) · [任务边界](../../skills-using/root/p-article-polishing/SKILL.md#任务边界)
2. **第 99 行，排除外因。** 无缺陷模型中观察到 X，只支持 X 在该模型条件下可以出现。把「确立本征」改为「特定外因在给定条件下并非必要」，例句用 `X also occurs in the defect-free model under [conditions] (Fig. N).`。有独立对照排查实验伪影时，再点名具体伪影。删掉笼统的 `spurious experimental conditions`。 [表达库](../../skills-using/root/p-article-polishing/references/language.md#比较对照与逐项对应)
3. **第 116 行，描述符相关与机制协同。** `correlate with` 和 `act in concert to produce` 共用一行，容易让同步变化被写成联合因果。描述符相关沿用下方已有的 `is associated with`，点名描述符和力学量。协同另列，使用条件写成「证据能区分各机制的单独贡献与联合作用」。缺少这种分界时，删去协同例句。 [表达库](../../skills-using/root/p-article-polishing/references/language.md#解释机理与因果)

## P1｜收紧会影响选句的规则

### 五篇 Zotero 语料与风格分桶

保留 DOI 和 Zotero 键，将「主要贡献」写成可查的用途，有对应条目的链接到 `language.md`。小节题目可缩为「Zotero 补充语料」，删去「原生英语或欧洲顶尖团队」和日常判断用不到的频次描述。 [语料登记，第 17–27 行](../../skills-using/root/p-article-polishing/references/corpus.md#扩展母语顶刊语料zotero-本地只读2026-12-12-核验并分桶)

| 语料 | 建议保留的查阅用途 |
| --- | --- |
| Wu–Curtin，Nature 2015 | 核对如何点名已排查的外因，以及如何限定排除范围。 |
| Liu–Curtin，Acta Materialia 2024 | 核对理论与模拟的比较口径和 0 K 结果的适用范围。 |
| Borges 等，Science Advances 2024 | 核对如何点名电子描述符和对应的力学量。 |
| Liu 等，Science 2022 | 核对多机制归因如何落到逐项证据。 |
| Li 等，Nature 2016 | 作为简洁句法的出处保留。现有标点和段落规则已给出日常写法。 |

风格分桶建议压成一句出处说明：「高扬老师组稿可查简洁句法实例，尹冰轮老师稿件可查位错术语和已有收敛性验证的写法。」常规入口已要求沿用目标稿体例并少用分号。句长和分号频次描述的是样本，无法支持「物理图像先行」，共同署名也不足以判定该套哪份样稿。若作者确认有独立偏好，再把具体动作写入现有「作者的格式习惯」。例如，明确采用该组风格且稿内无先例时，把数据结果和机理解释分别成句，并保留适用条件。 [语料登记，第 29–35 行](../../skills-using/root/p-article-polishing/references/corpus.md) · [作者的格式习惯](../../skills-using/root/p-article-polishing/SKILL.md#作者的格式习惯)

### 方法与验证的两行

- **第 60 行，稳健性。** `essential features` 缺少可核查对象，且原来「参数无文献值」的门槛不适用于稳健性结论。把使用条件改为「核心趋势或指标在已测试的扰动范围内保持，且有证据落点」。例句可用 `The [trend] persisted as [parameter] varied from A to B (Fig. N).`
- **第 61 行，定量吻合。** `reasonable quantitative agreement` 需要同一观测量、比较条件和差值。将第三列改成「报告吻合时给出比较量、条件和差值。使用 `confirm` 须有独立验证」。以同一数据拟合得到的吻合可以报告比较结果。

[表达库](../../skills-using/root/p-article-polishing/references/language.md#描述方法与验证) · [断言自检](../../skills-using/root/p-article-polishing/SKILL.md#1-断言尺度每句话都要能被查)

## P2｜删除重复表达与维护细节

- **第 98 行，删 `One effect of X is A; a second effect is B.`。** 枚举一项来源的两个效应无法判断主导因素。逐项组织证据已有段落自检覆盖。
- **第 101 行，删 `These two contributions lead respectively to A and B.`。** 原有 `correspond to ... respectively` 已覆盖逐项对应。`lead` 还会把对应写成因果。
- **第 100 行，跨体系对照只留一项用法。** 改成 `X has also been observed in Z under [conditions] [ref].`，要求同一现象和比较条件足够一致。共享机制须有单独证据。这一改法也省掉了新增分号。
- **第 162、170 行，把复验数字移出执行词表。** `accurately` 和 `additionally` 一处列为偶见，另一处写 `0 次`，计数范围未标清。词表只保留默认用法，明确 `additionally` 的限制是否仅限句首。若保留统计，在 `corpus.md` 写清原五篇和全部十篇各自的口径、短语是否计入，以及是否按句首和词形计数。`ref/` 五篇可称「原五篇」，清单只显式将其中两篇标为「本组接收稿」。

[表达库](../../skills-using/root/p-article-polishing/references/language.md) · [段落自检](../../skills-using/root/p-article-polishing/SKILL.md#2-段落尺度一段一个功能单向不回头)
