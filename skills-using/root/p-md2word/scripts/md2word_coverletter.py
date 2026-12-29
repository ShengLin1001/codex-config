#!/usr/bin/env python3
"""Convert a Markdown Revision Cover Letter into a publication-grade Word (.docx) document.

Design rules:
    - Optionally preserves official letterhead logo + #2D53A0 blue rule in header
      (extracted cleanly from a reference Cover Letter `.docx` via -template_docx).
    - Page setup follows p-md2word standard: A4 portrait (21.0 x 29.7 cm), 2.54 cm top/bottom,
      3.175 cm left/right margins, centered 9 pt Times New Roman PAGE footer.
    - All prose uses Times New Roman 12 pt (eastAsia SimSun) with 24.0 pt exact fixed line
      spacing baked into docDefaults, Normal, and Heading 1-3 styles so inline formulas never
      distort row heights. Header logo paragraph uses single spacing so it is never clipped.
    - Page 1 contains the self-contained Cover Letter (date/sender, bold resubmission header,
      salutation, first-line-indented body paragraphs, sign-off). Page 2 begins with Heading 1
      `List of Changes` (`page_break_before=True`), followed by Heading 2 change items
      (`keep_together=True`, no per-item page breaks).
    - Reuses sibling `md2word_rl.py` for plain-text index routing and Pandoc LaTeX -> VisualTeX-safe OMML.

Functions:
    fail                      -- Print error message and exit with code 1
    check_input_file          -- Verify an input file exists and return its resolved Path
    extract_letterhead_jpeg   -- Extract and crop letterhead image from reference Cover Letter
    parse_cover_letter_md     -- Parse Cover Letter Markdown into page-1 letter and List of Changes
    collect_cover_formulas    -- Collect all real inline LaTeX formulas needing Pandoc OMML conversion
    configure_cover_styles    -- Configure p-md2word exact-spacing styles tailored to Cover Letter
    add_letterhead_header     -- Add centered letterhead banner with bottom rule to header
    build_cover_letter_docx   -- Assemble and save the complete Cover Letter .docx document
"""

from __future__ import annotations

import argparse
import io
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt

PATH_SKILL_SCRIPTS = Path(__file__).resolve().parent
if str(PATH_SKILL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(PATH_SKILL_SCRIPTS))

import md2word_rl as rl  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

DEFAULT_BLUE_HEX = "2D53A0"
HEADER_LOGO_W_CM = 8.15
HEADER_CROP_TOP_FRAC = 0.11692
HEADER_CROP_BOT_FRAC = 0.09655
SENDER_FONT_PT = 10.5
SENDER_LINE_PT = 17.5


def fail(msg: str) -> None:
    """Print error and terminate."""
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def check_input_file(raw_path: str, label: str) -> Path:
    """Validate that an input file exists and return its resolved Path."""
    path_f = Path(raw_path).resolve()
    if not path_f.is_file():
        fail(f"{label} not found: {path_f}")
    return path_f


def extract_letterhead_jpeg(path_template_docx: Path) -> bytes:
    """Extract first media image from reference Cover Letter and trim top/bottom margins cleanly."""
    with zipfile.ZipFile(path_template_docx, "r") as zf:
        lmedia = [name for name in zf.namelist() if name.startswith("word/media/")]
        if not lmedia:
            fail(f"No letterhead image found inside {path_template_docx}")
        raw_img = zf.read(lmedia[0])

    with Image.open(io.BytesIO(raw_img)) as im:
        im_rgb = im.convert("RGB")
        w, h = im_rgb.size
        top_px = int(round(h * HEADER_CROP_TOP_FRAC))
        bot_px = int(round(h * (1.0 - HEADER_CROP_BOT_FRAC)))
        im_crop = im_rgb.crop((0, top_px, w, bot_px))
        buf = io.BytesIO()
        im_crop.save(buf, format="JPEG", quality=92, subsampling=0, optimize=True)
        return buf.getvalue()


def parse_cover_letter_md(path_md: Path) -> dict[str, Any]:
    """Parse Cover Letter Markdown into structured page-1 letter and optional page-2 List of Changes."""
    text = path_md.read_text(encoding="utf-8")
    lparts = re.split(r"(?m)^\s*---\s*$", text, maxsplit=1)

    lbody_blocks = [b.strip() for b in re.split(r"\r?\n\s*\r?\n", lparts[0].strip()) if b.strip()]
    lchange_blocks = (
        [b.strip() for b in re.split(r"\r?\n\s*\r?\n", lparts[1].strip()) if b.strip()]
        if len(lparts) == 2
        else []
    )

    if len(lbody_blocks) < 6:
        fail(f"Unexpected cover letter body block count ({len(lbody_blocks)}); need date/sender/subject/salutation/body/sign-off.")

    def _split_lines(blk: str) -> list[str]:
        return [ln.strip() for ln in re.split(r"\r?\n", blk) if ln.strip()]

    date_line = _split_lines(lbody_blocks[0])[0]
    lsender_lines = _split_lines(lbody_blocks[1])
    lsubject_lines = _split_lines(lbody_blocks[2])
    salutation = _split_lines(lbody_blocks[3])[0]
    lsignoff_lines = _split_lines(lbody_blocks[-1])
    lbody_paras = [" ".join(_split_lines(blk)) for blk in lbody_blocks[4:-1]]

    list_heading = lchange_blocks[0].strip() if lchange_blocks else ""
    lchange_items = [" ".join(_split_lines(blk)) for blk in lchange_blocks[1:]] if len(lchange_blocks) > 1 else []

    return {
        "date": date_line,
        "sender_lines": lsender_lines,
        "subject_lines": lsubject_lines,
        "salutation": salutation,
        "body_paras": lbody_paras,
        "signoff_lines": lsignoff_lines,
        "list_heading": list_heading,
        "change_items": lchange_items,
    }


def collect_cover_formulas(dict_parsed: dict[str, Any]) -> list[tuple[str, bool]]:
    """Collect every non-plain inline $...$ formula across all parsed Cover Letter blocks."""
    lformula: list[tuple[str, bool]] = []
    lall_text: list[str] = (
        [dict_parsed["date"], dict_parsed["salutation"], dict_parsed["list_heading"]]
        + dict_parsed["sender_lines"]
        + dict_parsed["subject_lines"]
        + dict_parsed["body_paras"]
        + dict_parsed["signoff_lines"]
        + dict_parsed["change_items"]
    )
    for txt in lall_text:
        if not txt:
            continue
        for m in rl.RE_INLINE_MATH.finditer(txt):
            expr_clean, _ = rl.strip_math_color_wrapper(m.group(1))
            if not rl.is_plain_body_math(expr_clean):
                math_part, _ = rl.split_trailing_angstrom(expr_clean)
                lformula.append((math_part, False))
    return lformula


def configure_cover_styles(doc: Document, fixed_line_pt: float) -> None:
    """Configure base styles via md2word_rl and tailor Heading 1/2 to clean black Cover Letter hierarchy."""
    rl.configure_base_styles(doc, fixed_line_pt=fixed_line_pt)

    dd = doc.styles.element.find(qn("w:docDefaults"))
    if dd is not None:
        rpr_def = dd.find(f"{qn('w:rPrDefault')}/{qn('w:rPr')}")
        if rpr_def is not None:
            rfonts = rpr_def.find(qn("w:rFonts"))
            if rfonts is None:
                rfonts = OxmlElement("w:rFonts")
                rpr_def.insert(0, rfonts)
            for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
                qattr = qn(f"w:{attr}")
                if qattr in rfonts.attrib:
                    del rfonts.attrib[qattr]
            rfonts.set(qn("w:ascii"), "Times New Roman")
            rfonts.set(qn("w:hAnsi"), "Times New Roman")
            rfonts.set(qn("w:cs"), "Times New Roman")
            rfonts.set(qn("w:eastAsia"), "宋体")

    st_h1 = doc.styles["Heading 1"]
    st_h1.font.color.rgb = rl.RGB_BLACK
    st_h1.font.bold = True
    st_h1.font.italic = False
    st_h1.font.underline = False
    st_h1.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    st_h1.paragraph_format.space_before = Pt(0)
    st_h1.paragraph_format.space_after = Pt(6.0)
    st_h1.paragraph_format.keep_with_next = True

    st_h2 = doc.styles["Heading 2"]
    st_h2.font.color.rgb = rl.RGB_BLACK
    st_h2.font.bold = False
    st_h2.font.italic = False
    st_h2.font.underline = False
    st_h2.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    st_h2.paragraph_format.space_before = Pt(0)
    st_h2.paragraph_format.space_after = Pt(6.0)
    st_h2.paragraph_format.keep_with_next = False
    st_h2.paragraph_format.keep_together = True


def _insert_bottom_border(para, hex_color: str = DEFAULT_BLUE_HEX, sz_eighth_pt: int = 18, space_pt: int = 4) -> None:
    """Insert a bottom paragraph border in strict OOXML CT_PPr XSD order."""
    ppr = para._p.get_or_add_pPr()
    old_bdr = ppr.find(qn("w:pBdr"))
    if old_bdr is not None:
        ppr.remove(old_bdr)
    pbdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'  <w:bottom w:val="single" w:sz="{sz_eighth_pt}" w:space="{space_pt}" w:color="{hex_color}"/>'
        f"</w:pBdr>"
    )
    set_pre_tags = {
        qn("w:pStyle"),
        qn("w:keepNext"),
        qn("w:keepLines"),
        qn("w:pageBreakBefore"),
        qn("w:framePr"),
        qn("w:widowControl"),
        qn("w:numPr"),
        qn("w:suppressLineNumbers"),
    }
    insert_idx = 0
    for idx, child in enumerate(list(ppr)):
        if child.tag in set_pre_tags:
            insert_idx = idx + 1
        else:
            break
    ppr.insert(insert_idx, pbdr)


def add_letterhead_header(section, logo_bytes: bytes, rule_color: str = DEFAULT_BLUE_HEX) -> None:
    """Populate the default header with centered logo banner and horizontal rule (single line spacing)."""
    header = section.header
    header.is_linked_to_previous = False
    para = header.paragraphs[0]
    # Header paragraph MUST use single line spacing so docDefaults exact 24 pt never clips the logo
    rl.configure_paragraph(
        para,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        fixed_line_pt=None,
        space_before_pt=0.0,
        space_after_pt=2.0,
    )
    _insert_bottom_border(para, hex_color=rule_color, sz_eighth_pt=18, space_pt=4)
    run = para.add_run()
    run.add_picture(io.BytesIO(logo_bytes), width=Cm(HEADER_LOGO_W_CM))


def build_cover_letter_docx(
    path_md: Path,
    path_out: Path,
    path_template_docx: Path | None = None,
    fixed_line_pt: float = rl.DEFAULT_FIXED_LINE_PT,
    rule_color: str = DEFAULT_BLUE_HEX,
) -> dict[str, int]:
    """Build and write the formatted Cover Letter .docx from Markdown and optional letterhead template."""
    dict_parsed = parse_cover_letter_md(path_md)
    logo_bytes = extract_letterhead_jpeg(path_template_docx) if path_template_docx is not None else None
    lformula = collect_cover_formulas(dict_parsed)
    dict_omml = rl.batch_convert_latex_to_omml(lformula)

    doc = Document()
    configure_cover_styles(doc, fixed_line_pt=fixed_line_pt)
    rl.ensure_math_settings(doc)

    sec = doc.sections[0]
    sec.page_width = Cm(rl.PAGE_W_CM)
    sec.page_height = Cm(rl.PAGE_H_CM)
    sec.top_margin = Cm(rl.MARGIN_TB_CM)
    sec.bottom_margin = Cm(rl.MARGIN_TB_CM)
    sec.left_margin = Cm(rl.MARGIN_LR_CM)
    sec.right_margin = Cm(rl.MARGIN_LR_CM)
    sec.header_distance = Cm(0.50)
    sec.footer_distance = Cm(1.60)

    if logo_bytes is not None:
        add_letterhead_header(sec, logo_bytes, rule_color=rule_color)
    rl.add_page_number_footer(sec)

    ltop_right = [dict_parsed["date"]] + dict_parsed["sender_lines"]
    for idx, line in enumerate(ltop_right):
        para = doc.add_paragraph()
        rl.configure_paragraph(
            para,
            align=WD_ALIGN_PARAGRAPH.RIGHT,
            fixed_line_pt=SENDER_LINE_PT,
            space_before_pt=2.0 if idx == 0 else 0.0,
            space_after_pt=12.0 if idx == len(ltop_right) - 1 else 0.0,
        )
        run = para.add_run(line)
        rl.set_run_font(run, size_pt=SENDER_FONT_PT, color=rl.RGB_BLACK)

    lsubj = dict_parsed["subject_lines"]
    for idx, line in enumerate(lsubj):
        para = doc.add_paragraph()
        rl.configure_paragraph(
            para,
            align=WD_ALIGN_PARAGRAPH.LEFT,
            fixed_line_pt=fixed_line_pt,
            space_after_pt=12.0 if idx == len(lsubj) - 1 else 0.0,
        )
        rl.append_rich_text(para, line, dict_omml=dict_omml, base_color=rl.RGB_BLACK)

    p_sal = doc.add_paragraph()
    rl.configure_paragraph(
        p_sal,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        fixed_line_pt=fixed_line_pt,
        space_after_pt=4.0,
    )
    rl.append_rich_text(p_sal, dict_parsed["salutation"], dict_omml=dict_omml, base_color=rl.RGB_BLACK)

    for body_txt in dict_parsed["body_paras"]:
        p_body = doc.add_paragraph()
        rl.configure_paragraph(
            p_body,
            align=WD_ALIGN_PARAGRAPH.JUSTIFY,
            first_line_cm=rl.FIRST_LINE_INDENT_CM,
            fixed_line_pt=fixed_line_pt,
        )
        rl.append_rich_text(p_body, body_txt, dict_omml=dict_omml, base_color=rl.RGB_BLACK)

    for idx, line in enumerate(dict_parsed["signoff_lines"]):
        p_sig = doc.add_paragraph()
        rl.configure_paragraph(
            p_sig,
            align=WD_ALIGN_PARAGRAPH.LEFT,
            fixed_line_pt=fixed_line_pt,
            space_before_pt=18.0 if idx == 0 else 0.0,
        )
        rl.append_rich_text(p_sig, line, dict_omml=dict_omml, base_color=rl.RGB_BLACK)

    if dict_parsed["list_heading"]:
        p_h1 = doc.add_paragraph(style="Heading 1")
        rl.configure_paragraph(
            p_h1,
            align=WD_ALIGN_PARAGRAPH.LEFT,
            fixed_line_pt=fixed_line_pt,
            space_after_pt=6.0,
            keep_with_next=True,
        )
        p_h1.paragraph_format.page_break_before = True
        h1_clean = re.sub(r"^\*\*(.+)\*\*$", r"\1", dict_parsed["list_heading"].strip())
        rl.append_rich_text(p_h1, h1_clean, dict_omml=dict_omml, base_color=rl.RGB_BLACK, base_bold=True)

        for item_txt in dict_parsed["change_items"]:
            p_item = doc.add_paragraph(style="Heading 2")
            rl.configure_paragraph(
                p_item,
                align=WD_ALIGN_PARAGRAPH.JUSTIFY,
                fixed_line_pt=fixed_line_pt,
                space_after_pt=6.0,
                keep_together=True,
            )
            rl.append_rich_text(p_item, item_txt, dict_omml=dict_omml, base_color=rl.RGB_BLACK)

    path_out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path_out))
    return {
        "body_paras": len(dict_parsed["body_paras"]),
        "change_items": len(dict_parsed["change_items"]),
        "omml_formulas": len(lformula),
        "unique_formulas": len(dict_omml),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Convert Markdown Revision Cover Letter to Word (.docx).")
    parser.add_argument("-input", required=True, help="Source Markdown Cover Letter path.")
    parser.add_argument("-output", required=True, help="Output Word (.docx) path.")
    parser.add_argument("-template_docx", default="", help="Optional reference Cover Letter .docx holding letterhead.")
    parser.add_argument("-line_spacing_pt", type=float, default=rl.DEFAULT_FIXED_LINE_PT, help="Fixed exact line spacing (pt).")
    parser.add_argument("-rule_color", default=DEFAULT_BLUE_HEX, help="Hex color for header bottom rule (default 2D53A0).")
    return parser


def main(largv: list[str] | None = None) -> None:
    ### ================ check ================
    args = build_parser().parse_args(largv)
    path_md = check_input_file(args.input, "Input Markdown")
    path_tpl = check_input_file(args.template_docx, "Template DOCX") if args.template_docx.strip() else None
    path_out = Path(args.output).resolve()
    if args.line_spacing_pt <= 0:
        fail(f"-line_spacing_pt must be positive, got {args.line_spacing_pt}")
    ### to here

    ### ================ main ================
    print("================ ▶️ MD -> WORD COVER LETTER EXPORT")
    print(f"📁 Input MD     : {path_md}")
    print(f"📁 Letterhead   : {path_tpl if path_tpl else '(none)'}")
    print(f"📁 Output DOCX  : {path_out}")
    print(f"📍 Fixed line   : {args.line_spacing_pt:.1f} pt")

    dict_stats = build_cover_letter_docx(
        path_md=path_md,
        path_out=path_out,
        path_template_docx=path_tpl,
        fixed_line_pt=args.line_spacing_pt,
        rule_color=args.rule_color.strip().lstrip("#") or DEFAULT_BLUE_HEX,
    )
    ### to here

    ### ================ summary ================
    size_kb = path_out.stat().st_size / 1024.0
    print("================ 📊 EXPORT SUMMARY")
    print(f"  ✅ Body paragraphs   : {dict_stats['body_paras']}")
    print(f"  ✅ List of Changes   : {dict_stats['change_items']} item(s)")
    print(f"  ✅ Inline OMML math  : {dict_stats['omml_formulas']} total ({dict_stats['unique_formulas']} unique)")
    print(f"  ✅ Output size       : {size_kb:.1f} KB")
    print("🎉 Done.")
    ### to here


if __name__ == "__main__":
    main()
