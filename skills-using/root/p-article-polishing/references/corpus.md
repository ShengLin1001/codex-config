# 语料来源与维护

仅在新增参考论文、查询来源文献 DOI 或整理历史修订记录时读取。

## 已发表参考语料（`ref/` 与本地 Zotero）

- `01-1597741298-837123.pdf` (*Nat. Nanotechnol.* 2018, `10.1038/s41565-017-0023-9`)：紧凑摘要、定量互证
- `01-1597741336-837125.pdf` (*Nat. Mater.* 2015, `10.1038/nmat4322`)：已知—未知对照、谨慎解释
- `01-1606899164-840005.pdf` (*PRL* 2020, `10.1103/PhysRevLett.125.226403`)：Letter 体例、理论验证
- `1-s2.0-S1359645426001060-main.pdf` (*Acta Mater.* 2026, `10.1016/j.actamat.2026.122000`)：高扬组短句与讨论结构基线
- `s41467-025-56047-x.pdf` (*Nat. Commun.* 2025, `10.1038/s41467-025-56047-x`)：高扬组实验—理论联合论证
- Zotero 补充复验（5 篇，`XQRNZVQ7`, `JFCS37MK`, `49L5Q34L`, `HCHSW5FG`, `DHHZ9GB7`）确认 50 词 LLM 模型腔禁表绝大部分零出现。合作导师尹冰轮稿件（`34KINXBB`, `BQPXMXQR`）仅查位错力学精确术语与收敛验证。

## 历史修订提取与维护

读取 DOCX 修订与批注：`python scripts/extract_docx_revisions.py "<manuscript.docx>" -author "<name>"`。新经验先追加 `inbox.md`，跨项目蒸馏后再合入 `SKILL.md` / `language.md` / `structure.md`，保持精简不重复。
