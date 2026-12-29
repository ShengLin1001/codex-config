#!/usr/bin/env python3
"""Deterministic publication-grade figure QA linter for p-plot-figure.

Checks enforced:
    1. PNG outer border purity (all 4 borders >= 99% pure white RGB >= 250; catches grey/black export seams).
    2. PNG DPI >= 300 (or fallback long-edge >= 1800 px warning if DPI metadata is absent).
    3. PPTX zero 'Lucida Sans Unicode' font usage (prevents mixed-font overbar hacks).
    4. PPTX non-panel-letter short title shapes zero bold (<a:rPr b="1"/> forbidden on subplot titles).
    5. PPTX scale-bar text vs bar horizontal center alignment error <= 0.02 in (18288 EMU).
    6. Optional (-check_polarity): compare grayscale skewness sign between experimental & simulated
       real-space ROI crops so bright-column vs dark-column contrast inversion is never misreported as matching.

Functions:
    fail                  -- Print error and exit(1)
    warn                  -- Print standardized warning
    check_png_quality     -- Check white outer borders and DPI of exported PNG
    check_pptx_quality    -- Inspect PPTX slides XML for font, bold title, and scale-bar alignment
    compute_gray_skew     -- Compute sample grayscale intensity skewness of an image
    check_polarity_match  -- Compare real-space exp vs sim contrast polarity via skewness sign
    run_self_test         -- Execute built-in unit self-test on synthetic PNG & PPTX cases
    build_parser          -- Build CLI parser (single-dash underscore flags)
"""

from __future__ import annotations

import argparse
import math
import re
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

Image.MAX_IMAGE_PIXELS = None

EMU_PER_INCH = 914400.0
NS_PPT = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}
RE_SCALE_TEXT = re.compile(r"^\s*\d+(?:\.\d+)?\s*(?:nm|μm|um|pm|Å|A|nm[\u207b\-]?1)\s*$", re.IGNORECASE)
RE_PANEL_LETTER = re.compile(r"^\(?[a-zA-Z]\)?$")
RE_LEGEND_FIG_PAREN = re.compile(r"\(\s*Figs?\.\s*\d", re.IGNORECASE)
SET_ALLOWED_BOLD_TAGS = {"exp.", "sim.", "exp", "sim", "fft", "saed"}


def fail(msg: str) -> None:
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def warn(msg: str) -> None:
    print(f"⚠️  {msg}")


def check_png_quality(path_png: Path, min_dpi: int = 300) -> tuple[list[str], list[str], dict]:
    """Check 4-edge pure-white background and DPI metadata of a raster PNG."""
    if not path_png.is_file():
        fail(f"PNG not found: {path_png}")
    lerr: list[str] = []
    lwarn: list[str] = []
    with Image.open(path_png) as im:
        w_px, h_px = im.size
        dpi_info = im.info.get("dpi")
        rgb = im.convert("RGB")
        px = rgb.load()

        # Sample outer 2-pixel ring along all 4 edges
        lborder_coords: list[tuple[int, int]] = []
        ring = min(2, w_px, h_px)
        for y in range(ring):
            for x in range(w_px):
                lborder_coords.append((x, y))
                lborder_coords.append((x, h_px - 1 - y))
        for x in range(ring):
            for y in range(ring, h_px - ring):
                lborder_coords.append((x, y))
                lborder_coords.append((w_px - 1 - x, y))

        n_total = max(1, len(lborder_coords))
        n_nonwhite = 0
        for x, y in lborder_coords:
            r, g, b = px[x, y]
            if r < 250 or g < 250 or b < 250:
                n_nonwhite += 1
        nonwhite_ratio = n_nonwhite / n_total
        if nonwhite_ratio > 0.01:
            lerr.append(
                f"PNG border not pure white: {nonwhite_ratio * 100:.2f}% non-white border pixels (>1%) in {path_png.name}"
            )

        dpi_x = float(dpi_info[0]) if (isinstance(dpi_info, (tuple, list)) and len(dpi_info) >= 2) else 0.0
        if dpi_x > 0:
            if dpi_x < min_dpi - 1.0:
                lerr.append(f"PNG DPI too low: {dpi_x:.1f} < {min_dpi} dpi ({path_png.name})")
        else:
            if max(w_px, h_px) < 1800:
                lerr.append(f"PNG missing DPI metadata and low resolution ({w_px}x{h_px} px < 1800 px)")
            else:
                lwarn.append(f"PNG missing DPI metadata (size {w_px}x{h_px} px; verify >= {min_dpi} dpi on print width)")

    return lerr, lwarn, {"width_px": w_px, "height_px": h_px, "dpi": round(dpi_x, 1), "nonwhite_pct": round(nonwhite_ratio * 100, 2)}


def _parse_shape_box(sp) -> tuple[float, float, float, float] | None:
    """Return (x_in, y_in, w_in, h_in) of a PPTX shape if xfrm is present."""
    xfrm = sp.find("p:spPr/a:xfrm", NS_PPT)
    if xfrm is None:
        return None
    off = xfrm.find("a:off", NS_PPT)
    ext = xfrm.find("a:ext", NS_PPT)
    if off is None or ext is None:
        return None
    x = float(off.attrib.get("x", "0")) / EMU_PER_INCH
    y = float(off.attrib.get("y", "0")) / EMU_PER_INCH
    w = float(ext.attrib.get("cx", "0")) / EMU_PER_INCH
    h = float(ext.attrib.get("cy", "0")) / EMU_PER_INCH
    return x, y, w, h


def check_pptx_quality(path_pptx: Path, max_scalebar_offset_in: float = 0.02) -> tuple[list[str], list[str], dict]:
    """Inspect PPTX slide XMLs for Lucida Sans Unicode, bold non-panel titles, and scale-bar alignment."""
    if not path_pptx.is_file():
        fail(f"PPTX not found: {path_pptx}")
    lerr: list[str] = []
    lwarn: list[str] = []
    n_slides = 0
    n_scalebars = 0

    with zipfile.ZipFile(path_pptx, "r") as zf:
        lslide = sorted(
            [n for n in zf.namelist() if re.match(r"^ppt/slides/slide\d+\.xml$", n)],
            key=lambda s: int(re.search(r"slide(\d+)\.xml$", s).group(1)),
        )
        n_slides = len(lslide)
        for slide_name in lslide:
            root = ET.fromstring(zf.read(slide_name))

            # 1. Zero Lucida Sans Unicode across all typeface attributes
            for el in root.iter():
                tf = el.attrib.get("typeface", "")
                if tf.lower() == "lucida sans unicode":
                    lerr.append(f"{slide_name}: forbidden font 'Lucida Sans Unicode' found")

            lbars: list[tuple[float, float, float, float]] = []
            lscale_texts: list[tuple[str, float, float, float, float]] = []

            for sp in root.findall(".//p:sp", NS_PPT):
                box = _parse_shape_box(sp)
                lruns = sp.findall(".//a:r", NS_PPT)
                full_txt = "".join((r.findtext("a:t", default="", namespaces=NS_PPT) or "") for r in lruns).strip()

                # Collect thin horizontal bars as scale-bar candidates (0.15-2.5 in wide, <= 0.12 in tall, no text)
                if box is not None and not full_txt:
                    x, y, w, h = box
                    if 0.15 <= w <= 2.5 and 0.0 <= h <= 0.12:
                        lbars.append(box)
                    continue

                if not full_txt:
                    continue

                if RE_LEGEND_FIG_PAREN.search(full_txt):
                    lwarn.append(f"{slide_name}: redundant '(Fig. X)' reference in figure/legend text -> {full_txt!r}")

                # Collect scale-bar label candidates
                if box is not None and RE_SCALE_TEXT.match(full_txt):
                    lscale_texts.append((full_txt, *box))
                    continue

                # 2. Non-panel-letter short title bold check (skip single letters a/b/c, Exp./Sim., long sentences)
                if (
                    len(full_txt) <= 45
                    and not RE_PANEL_LETTER.match(full_txt)
                    and full_txt.lower() not in SET_ALLOWED_BOLD_TAGS
                    and not full_txt.endswith(".")
                ):
                    has_bold = any(
                        (r.find("a:rPr", NS_PPT) is not None and r.find("a:rPr", NS_PPT).attrib.get("b") in ("1", "true"))
                        for r in lruns
                    )
                    if has_bold:
                        lerr.append(f"{slide_name}: bold non-panel title text found -> {full_txt!r}")

            # 3. Match each scale-bar text to its closest thin bar within vertical 0.45 in and horizontal overlap
            for txt, tx, ty, tw, th in lscale_texts:
                tcx = tx + tw / 2.0
                tcy = ty + th / 2.0
                best_bar = None
                best_dy = 999.0
                for bx, by, bw, bh in lbars:
                    bcx = bx + bw / 2.0
                    bcy = by + bh / 2.0
                    dy = abs(tcy - bcy)
                    if dy <= 0.45 and abs(tcx - bcx) <= max(tw, bw) + 0.5:
                        if dy < best_dy:
                            best_dy = dy
                            best_bar = (bx, by, bw, bh)
                if best_bar is not None:
                    n_scalebars += 1
                    bcx = best_bar[0] + best_bar[2] / 2.0
                    dx = abs(tcx - bcx)
                    if dx > max_scalebar_offset_in:
                        lerr.append(
                            f"{slide_name}: scale-bar '{txt}' horizontal center offset {dx:.4f} in > {max_scalebar_offset_in:.3f} in"
                        )

    return lerr, lwarn, {"slides": n_slides, "scalebars_checked": n_scalebars}


def compute_gray_skew(path_img: Path) -> float:
    """Compute sample grayscale skewness (positive = bright spots on dark background; negative = inverse)."""
    if not path_img.is_file():
        fail(f"Image not found for polarity check: {path_img}")
    with Image.open(path_img) as im:
        gray = im.convert("L")
        lvals = list(gray.tobytes())
    n = len(lvals)
    if n < 16:
        return 0.0
    mean_v = sum(lvals) / n
    var_v = sum((v - mean_v) ** 2 for v in lvals) / n
    if var_v <= 1e-12:
        return 0.0
    std_v = math.sqrt(var_v)
    m3 = sum((v - mean_v) ** 3 for v in lvals) / n
    return m3 / (std_v ** 3)


def check_polarity_match(path_exp: Path, path_sim: Path) -> tuple[list[str], list[str], dict]:
    """Verify exp and sim real-space crops share the same grayscale skewness sign."""
    skew_exp = compute_gray_skew(path_exp)
    skew_sim = compute_gray_skew(path_sim)
    lerr: list[str] = []
    lwarn: list[str] = []
    if abs(skew_exp) < 0.05 or abs(skew_sim) < 0.05:
        lwarn.append(f"Near-zero grayscale skewness (exp={skew_exp:+.3f}, sim={skew_sim:+.3f}); verify contrast polarity visually")
    elif skew_exp * skew_sim < 0:
        lerr.append(
            f"Real-space contrast polarity mismatch: exp skew={skew_exp:+.3f} vs sim skew={skew_sim:+.3f} (bright/dark inverted)"
        )
    return lerr, lwarn, {"skew_exp": round(skew_exp, 4), "skew_sim": round(skew_sim, 4)}


def _build_mock_pptx(path_out: Path, slide_xml: str) -> None:
    with zipfile.ZipFile(path_out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ppt/slides/slide1.xml", slide_xml.encode("utf-8"))


def run_self_test() -> int:
    """Verify PNG border/DPI checks, PPTX font/bold-title/scale-bar checks, and contrast polarity checks."""
    print("================ ▶️ Running built-in self-test for check_figure_qa.py")
    with tempfile.TemporaryDirectory(prefix="fig-qa-") as tmp:
        path_tmp = Path(tmp)

        # 1. Good PNG (white border, 300 dpi) vs Bad PNG (grey border, 96 dpi)
        p_good_png = path_tmp / "good.png"
        Image.new("RGB", (600, 400), (255, 255, 255)).save(p_good_png, dpi=(300, 300))
        lerr, _, _ = check_png_quality(p_good_png)
        assert not lerr, lerr

        p_bad_png = path_tmp / "bad.png"
        Image.new("RGB", (600, 400), (200, 200, 200)).save(p_bad_png, dpi=(96, 96))
        lerr_b, _, _ = check_png_quality(p_bad_png)
        assert len(lerr_b) == 2, lerr_b

        # 2. Good PPTX (panel letter bold OK, title normal, centered scale bar) vs Bad PPTX
        ns_decl = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
        good_slide = f"""<?xml version="1.0" encoding="UTF-8"?>
        <p:sld {ns_decl}><p:cSld><p:spTree>
          <p:sp><p:spPr><a:xfrm><a:off x="91440" y="91440"/><a:ext cx="200000" cy="200000"/></a:xfrm></p:spPr>
            <p:txBody><a:p><a:r><a:rPr b="1"/><a:t>a</a:t></a:r></a:p></p:txBody></p:sp>
          <p:sp><p:spPr><a:xfrm><a:off x="914400" y="91440"/><a:ext cx="1828800" cy="300000"/></a:xfrm></p:spPr>
            <p:txBody><a:p><a:r><a:rPr b="0"><a:latin typeface="Arial"/></a:rPr><a:t>FCC Au</a:t></a:r></a:p></p:txBody></p:sp>
          <p:sp><p:spPr><a:xfrm><a:off x="914400" y="914400"/><a:ext cx="914400" cy="45720"/></a:xfrm></p:spPr></p:sp>
          <p:sp><p:spPr><a:xfrm><a:off x="914400" y="700000"/><a:ext cx="914400" cy="180000"/></a:xfrm></p:spPr>
            <p:txBody><a:p><a:r><a:rPr><a:latin typeface="Arial"/></a:rPr><a:t>2 nm</a:t></a:r></a:p></p:txBody></p:sp>
        </p:spTree></p:cSld></p:sld>"""
        p_good_pptx = path_tmp / "good.pptx"
        _build_mock_pptx(p_good_pptx, good_slide)
        lerr_pg, _, st_pg = check_pptx_quality(p_good_pptx)
        assert not lerr_pg and st_pg["scalebars_checked"] == 1, (lerr_pg, st_pg)

        bad_slide = f"""<?xml version="1.0" encoding="UTF-8"?>
        <p:sld {ns_decl}><p:cSld><p:spTree>
          <p:sp><p:spPr><a:xfrm><a:off x="914400" y="91440"/><a:ext cx="1828800" cy="300000"/></a:xfrm></p:spPr>
            <p:txBody><a:p><a:r><a:rPr b="1"><a:latin typeface="Lucida Sans Unicode"/></a:rPr><a:t>FCC Au (Fig. 6)</a:t></a:r></a:p></p:txBody></p:sp>
          <p:sp><p:spPr><a:xfrm><a:off x="914400" y="914400"/><a:ext cx="914400" cy="45720"/></a:xfrm></p:spPr></p:sp>
          <p:sp><p:spPr><a:xfrm><a:off x="1000000" y="700000"/><a:ext cx="914400" cy="180000"/></a:xfrm></p:spPr>
            <p:txBody><a:p><a:r><a:rPr><a:latin typeface="Arial"/></a:rPr><a:t>2 nm</a:t></a:r></a:p></p:txBody></p:sp>
        </p:spTree></p:cSld></p:sld>"""
        p_bad_pptx = path_tmp / "bad.pptx"
        _build_mock_pptx(p_bad_pptx, bad_slide)
        lerr_pb, lwarn_pb, _ = check_pptx_quality(p_bad_pptx)
        assert len(lerr_pb) == 3, lerr_pb  # Lucida + bold title + offset scalebar
        assert len(lwarn_pb) == 1 and "Fig. 6" in lwarn_pb[0], lwarn_pb

        # 3. Polarity check (bright spots on dark bg vs dark spots on bright bg)
        im_pos = Image.new("L", (40, 40), 30)
        for x in range(18, 22):
            for y in range(18, 22):
                im_pos.putpixel((x, y), 240)
        im_neg = Image.new("L", (40, 40), 225)
        for x in range(18, 22):
            for y in range(18, 22):
                im_neg.putpixel((x, y), 15)
        p_pos = path_tmp / "pos.png"
        p_neg = path_tmp / "neg.png"
        im_pos.save(p_pos)
        im_neg.save(p_neg)
        lerr_pol_ok, _, _ = check_polarity_match(p_pos, p_pos)
        assert not lerr_pol_ok, lerr_pol_ok
        lerr_pol_bad, _, _ = check_polarity_match(p_pos, p_neg)
        assert len(lerr_pol_bad) == 1, lerr_pol_bad

    print("✅ All check_figure_qa.py built-in self-test assertions passed.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Deterministic publication-grade figure QA linter (PNG/PPTX/polarity).")
    parser.add_argument("-png", default="", help="Path to exported PNG figure to audit")
    parser.add_argument("-pptx", default="", help="Optional path to source PPTX to audit fonts/titles/scalebars")
    parser.add_argument("-min_dpi", type=int, default=300, help="Minimum required PNG DPI (default 300)")
    parser.add_argument("-max_scalebar_offset_in", type=float, default=0.02, help="Max allowed scale-bar center offset in inches (default 0.02)")
    parser.add_argument("-check_polarity", action="store_true", help="Compare real-space exp vs sim grayscale skewness polarity")
    parser.add_argument("-exp_png", default="", help="Experimental real-space ROI crop PNG (with -check_polarity)")
    parser.add_argument("-sim_png", default="", help="Simulated real-space ROI crop PNG (with -check_polarity)")
    parser.add_argument("-self_test", action="store_true", help="Run built-in self-test and exit")
    return parser


def main() -> int:
    ### ================ check ================
    args = build_parser().parse_args()
    if args.self_test:
        return run_self_test()
    if not (args.png.strip() or args.pptx.strip() or args.check_polarity):
        fail("Provide at least one of -png, -pptx, -check_polarity, or -self_test.")
    if args.check_polarity and not (args.exp_png.strip() and args.sim_png.strip()):
        fail("-check_polarity requires both -exp_png and -sim_png.")
    ### to here

    ### ================ main ================
    print("================ 🔍 Publication Figure QA")
    lerr: list[str] = []
    lwarn: list[str] = []

    if args.png.strip():
        e, w, st = check_png_quality(Path(args.png).resolve(), min_dpi=args.min_dpi)
        lerr.extend(e)
        lwarn.extend(w)
        print(f"  📊 PNG : {st['width_px']}x{st['height_px']} px | dpi={st['dpi']} | nonwhite_border={st['nonwhite_pct']}%")

    if args.pptx.strip():
        e, w, st = check_pptx_quality(Path(args.pptx).resolve(), max_scalebar_offset_in=args.max_scalebar_offset_in)
        lerr.extend(e)
        lwarn.extend(w)
        print(f"  📊 PPTX: {st['slides']} slide(s) | scalebars_checked={st['scalebars_checked']}")

    if args.check_polarity:
        e, w, st = check_polarity_match(Path(args.exp_png).resolve(), Path(args.sim_png).resolve())
        lerr.extend(e)
        lwarn.extend(w)
        print(f"  📊 Polarity: exp_skew={st['skew_exp']:+.4f} | sim_skew={st['skew_sim']:+.4f}")

    for item in lwarn:
        warn(item)
    for item in lerr:
        print(f"  ❌ {item}")

    if lerr:
        print(f"❌ FIGURE QA FAILED ({len(lerr)} error(s)).")
        return 1
    print("🎉 FIGURE QA PASSED (0 errors).")
    return 0
    ### to here


if __name__ == "__main__":
    raise SystemExit(main())
