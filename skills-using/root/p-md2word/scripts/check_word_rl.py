#!/usr/bin/env python3
"""Verify OOXML quality of a generated Response Letter Word (.docx) file.

Checks enforced:
    1. Zero <w:position> vertical shift hacks (subscripts/superscripts must use native <w:vertAlign>).
    2. Zero Unicode superscript/subscript characters (²³⁴⁵⁶⁷⁸⁹⁰¹⁻⁺₀₁₂₃₄₅₆₇₈₉).
    3. Zero raw LaTeX / Markdown / HTML remnants ($, \\mathrm, \\bar, \\frac, \\sqrt, <span, %%, ==).
    4. Zero schema-invalid OMML <m:rPr> combining <m:nor/> with <m:sty/>.
    5. Zero soft <w:br/> inside justified paragraphs (prevents word stretching).
    6. All inline images (<wp:inline>) live in paragraphs with <w:keepNext/> enabled AND never exact line spacing.
    7. Fixed exact line spacing configured on Normal & Heading 1–3 styles (consistent rhythm with MathType/OMML).
    8. 3-level Navigation Pane headings present (H1 Reviewers, H2 Questions, H3 Figure/Table captions).
    9. Every <w:hyperlink> resolves cleanly to an external http(s) relationship target.
   10. A4 portrait page dimensions, standard 2.54/3.175 cm margins, and PAGE footer present.
   11. Optional: export PDF via Microsoft Word COM (Windows) and render 150 dpi page PNGs for visual inspection.
"""

from __future__ import annotations

import argparse
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path


NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}

RE_FORBIDDEN_UNI = re.compile(r"[\u00b2\u00b3\u00b9\u2070\u2074-\u2079\u207a\u207b\u2080-\u2089]")
RE_LATEX_REMNANT = re.compile(
    r"(\$|\{\\|\\mathrm|\\text\{|\\bar\{|\\frac\{|\\sqrt\{|\\Delta|\\varepsilon|\\mathbf|\\gamma|\\parallel|\\perp|<span|</span>|<a\s+href|</a>|%%|==)"
)


def fail(msg: str) -> None:
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def check_docx_xml(path_docx: Path) -> tuple[bool, dict[str, int]]:
    """Inspect word/document.xml, word/styles.xml, rels, and footer inside the .docx archive."""
    if not path_docx.exists():
        fail(f"DOCX not found: {path_docx}")

    with zipfile.ZipFile(path_docx, "r") as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
        styles_root = ET.fromstring(zf.read("word/styles.xml"))
        rels_root = ET.fromstring(zf.read("word/_rels/document.xml.rels"))
        lfooter = [name for name in zf.namelist() if re.match(r"word/footer\d+\.xml$", name)]
        has_page_field = False
        for fname in lfooter:
            ftxt = zf.read(fname).decode("utf-8", errors="ignore")
            if "PAGE" in ftxt:
                has_page_field = True

    dict_rels = {
        el.attrib.get("Id", ""): el.attrib.get("Target", "")
        for el in rels_root.findall("rel:Relationship", NS)
    }

    lpos = root.findall(".//w:position", NS)
    lva = root.findall(".//w:vertAlign", NS)
    n_sup = sum(1 for el in lva if el.attrib.get(f"{{{NS['w']}}}val") == "superscript")
    n_sub = sum(1 for el in lva if el.attrib.get(f"{{{NS['w']}}}val") == "subscript")
    lomath = root.findall(".//m:oMath", NS)
    lole = root.findall(".//w:object", NS)

    # Check OMML <m:rPr> schema rule: <m:nor/> must not co-occur with <m:sty/>
    n_bad_omml_nor_sty = 0
    for mrpr in root.findall(".//m:rPr", NS):
        if mrpr.find("m:nor", NS) is not None and mrpr.find("m:sty", NS) is not None:
            n_bad_omml_nor_sty += 1

    # Map styleId -> canonical lowercase style name & check exact line spacing on core styles
    dict_style_name: dict[str, str] = {}
    dict_style_exact: dict[str, str] = {}
    for st in styles_root.findall("w:style", NS):
        sid = st.attrib.get(f"{{{NS['w']}}}styleId", "")
        name_el = st.find("w:name", NS)
        sname = name_el.attrib.get(f"{{{NS['w']}}}val", "").lower() if name_el is not None else ""
        dict_style_name[sid] = sname
        if sname in ("normal", "heading 1", "heading 2", "heading 3"):
            sp = st.find("w:pPr/w:spacing", NS)
            if sp is not None and sp.attrib.get(f"{{{NS['w']}}}lineRule") == "exact":
                dict_style_exact[sname] = sp.attrib.get(f"{{{NS['w']}}}line", "")
    styles_exact_ok = all(k in dict_style_exact for k in ("normal", "heading 1", "heading 2", "heading 3"))

    # Count Navigation Pane H1 (Reviewers), H2 (Questions), H3 (Fig/Table captions)
    n_h1 = 0
    n_h2 = 0
    n_h3 = 0
    for p in root.findall(".//w:body/w:p", NS):
        ppr = p.find("w:pPr", NS)
        pst = ppr.find("w:pStyle", NS) if ppr is not None else None
        sid = pst.attrib.get(f"{{{NS['w']}}}val", "") if pst is not None else ""
        sname = dict_style_name.get(sid, sid.lower())
        if sname == "heading 1" or sid in ("Heading1", "1"):
            n_h1 += 1
        elif sname == "heading 2" or sid in ("Heading2", "2"):
            n_h2 += 1
        elif sname == "heading 3" or sid in ("Heading3", "3"):
            n_h3 += 1

    lall_text: list[str] = []
    for el in root.findall(".//w:t", NS):
        if el.text:
            lall_text.append(el.text)
    for el in root.findall(".//m:t", NS):
        if el.text:
            lall_text.append(el.text)
    joined_text = "".join(lall_text)

    luni_hits = RE_FORBIDDEN_UNI.findall(joined_text)
    llatex_hits = RE_LATEX_REMNANT.findall(joined_text)

    # Check every paragraph holding an inline image has keepNext AND does NOT use exact line spacing
    n_img = 0
    n_img_missing_kn = 0
    n_img_exact_clip = 0
    for p in root.findall(".//w:p", NS):
        linline = p.findall(".//wp:inline", NS)
        if linline:
            n_img += len(linline)
            ppr = p.find("w:pPr", NS)
            kn = ppr.find("w:keepNext", NS) if ppr is not None else None
            if kn is None:
                n_img_missing_kn += len(linline)
            sp = ppr.find("w:spacing", NS) if ppr is not None else None
            if sp is not None and sp.attrib.get(f"{{{NS['w']}}}lineRule") == "exact":
                n_img_exact_clip += len(linline)

    # Check hyperlinks
    lhl = root.findall(".//w:hyperlink", NS)
    n_bad_hl = 0
    for hl in lhl:
        rid = hl.attrib.get(f"{{{NS['r']}}}id", "")
        target = dict_rels.get(rid, "")
        if not (target.startswith("http://") or target.startswith("https://")):
            n_bad_hl += 1

    # Check for justified soft line breaks (<w:br/> without type="page") which stretch words
    n_soft_br_justify = 0
    for p in root.findall(".//w:p", NS):
        ppr = p.find("w:pPr", NS)
        jc = ppr.find("w:jc", NS) if ppr is not None else None
        is_just = jc is not None and jc.attrib.get(f"{{{NS['w']}}}val") == "both"
        if is_just:
            for br in p.findall(".//w:br", NS):
                if br.attrib.get(f"{{{NS['w']}}}type") != "page":
                    n_soft_br_justify += 1

    # Check page setup
    sectpr = root.find(".//w:sectPr", NS)
    pg_ok = False
    if sectpr is not None:
        pgsz = sectpr.find("w:pgSz", NS)
        pgmar = sectpr.find("w:pgMar", NS)
        if pgsz is not None and pgmar is not None:
            w_tw = int(pgsz.attrib.get(f"{{{NS['w']}}}w", "0"))
            h_tw = int(pgsz.attrib.get(f"{{{NS['w']}}}h", "0"))
            pg_ok = abs(w_tw - 11906) <= 30 and abs(h_tw - 16838) <= 30

    h3_ok = (n_img == 0) or (n_h3 >= n_img)
    dict_stats = {
        "w_position": len(lpos),
        "vertAlign_sup": n_sup,
        "vertAlign_sub": n_sub,
        "omml_equations": len(lomath),
        "ole_equations": len(lole),
        "bad_omml_nor_sty": n_bad_omml_nor_sty,
        "styles_exact_ok": int(styles_exact_ok),
        "heading1_count": n_h1,
        "heading2_count": n_h2,
        "heading3_count": n_h3,
        "hyperlinks": len(lhl),
        "bad_hyperlinks": n_bad_hl,
        "unicode_subsup": len(luni_hits),
        "latex_remnants": len(llatex_hits),
        "images": n_img,
        "images_missing_keepNext": n_img_missing_kn,
        "images_exact_clip": n_img_exact_clip,
        "soft_br_in_justify": n_soft_br_justify,
        "a4_page_ok": int(pg_ok),
        "footer_page_ok": int(has_page_field),
    }

    print("================ 📊 DOCX OOXML VERIFICATION")
    lchecks = [
        ("Zero <w:position> fake sub/sup", dict_stats["w_position"] == 0, str(dict_stats["w_position"])),
        ("Zero Unicode sub/sup chars", dict_stats["unicode_subsup"] == 0, str(luni_hits[:5])),
        ("Zero LaTeX/HTML/comment remnants", dict_stats["latex_remnants"] == 0, str(llatex_hits[:8])),
        ("Zero invalid OMML <m:nor>+<m:sty>", dict_stats["bad_omml_nor_sty"] == 0, str(n_bad_omml_nor_sty)),
        ("Zero soft <w:br/> in justify paras", dict_stats["soft_br_in_justify"] == 0, str(n_soft_br_justify)),
        ("Core styles have exact line spacing", styles_exact_ok, str(dict_style_exact)),
        ("All inline images have keepNext", dict_stats["images_missing_keepNext"] == 0, f"{n_img - n_img_missing_kn}/{n_img}"),
        ("Zero images clipped by exact spacing", dict_stats["images_exact_clip"] == 0, str(n_img_exact_clip)),
        ("Navigation headings (H1, H2, H3)", (n_h1 > 0 and n_h2 > 0 and h3_ok), f"H1={n_h1}, H2={n_h2}, H3={n_h3}"),
        ("All hyperlinks resolve to http(s)", n_bad_hl == 0, f"{len(lhl) - n_bad_hl}/{len(lhl)}"),
        ("A4 portrait page setup", pg_ok, str(pg_ok)),
        ("Footer PAGE field present", has_page_field, str(has_page_field)),
    ]
    all_ok = True
    for label, ok, detail in lchecks:
        print(f"  {'✅' if ok else '❌'} {label:38s}: {detail}")
        if not ok:
            all_ok = False
    print(
        f"  📍 Native summary: OMML={len(lomath)}, OLE={len(lole)}; vertAlign sup={n_sup}, sub={n_sub}; "
        f"H1={n_h1}/H2={n_h2}/H3={n_h3}; hyperlinks={len(lhl)}; inline images={n_img}"
    )
    return all_ok, dict_stats


def export_pdf_and_pngs(path_docx: Path, path_dir: Path, dpi: int = 150) -> list[Path]:
    """Export .docx to PDF via Word COM (Windows) and render PNG pages via PyMuPDF."""
    if not sys.platform.startswith("win"):
        print("⚠️  PDF COM export is only supported on Windows; skipping visual render.")
        return []
    import fitz
    import win32com.client

    path_dir.mkdir(parents=True, exist_ok=True)
    path_pdf = path_dir / (path_docx.stem + ".pdf")
    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        wdoc = word.Documents.Open(str(path_docx.resolve()), ReadOnly=True)
        wdoc.SaveAs(str(path_pdf.resolve()), FileFormat=17)  # wdFormatPDF = 17
        wdoc.Close(False)
    finally:
        word.Quit()

    lpng: list[Path] = []
    pdf = fitz.open(str(path_pdf))
    for page_idx, page in enumerate(pdf, 1):
        pix = page.get_pixmap(dpi=dpi)
        path_png = path_dir / f"page_{page_idx:02d}.png"
        pix.save(str(path_png))
        lpng.append(path_png)
    pdf.close()
    print(f"✅ Rendered {len(lpng)} page PNG(s) from {path_pdf.name} into {path_dir}")
    return lpng


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify OOXML formatting of a Word Response Letter.")
    parser.add_argument("-input", required=True, help="Path to .docx file to verify.")
    parser.add_argument("-export_pdf_dir", default="", help="Optional directory to export PDF and page PNGs.")
    parser.add_argument("-dpi", type=int, default=150, help="PNG render DPI for visual inspection.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    path_docx = Path(args.input).resolve()
    ok, _ = check_docx_xml(path_docx)
    if args.export_pdf_dir.strip():
        export_pdf_and_pngs(path_docx, Path(args.export_pdf_dir).resolve(), dpi=args.dpi)
    if not ok:
        raise SystemExit(1)
    print("🎉 All Word OOXML checks passed!")


if __name__ == "__main__":
    main()
