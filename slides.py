"""Slide deck PDF -> Markdown: page picture, exact PDF text, and a reading of the charts.

Usage: python slides.py <pdf folder> <output folder>. Existing outputs are skipped.
"""
import base64
import sys
from pathlib import Path

import pymupdf

import local_vision
import second_reading


def convert(pdf: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / f"{pdf.stem}.slides.md"
    if md.exists():
        return md
    assets = out_dir / f"{pdf.stem}_slides"
    assets.mkdir(exist_ok=True)
    lines = [f"# Slides: {pdf.stem}", ""]
    with pymupdf.open(pdf) as doc:
        for number, page in enumerate(doc, 1):
            zoom = 2560 / page.rect.width                 # sharper than a 1080p video frame
            image = assets / f"page_{number:03}.jpg"
            page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).save(str(image), jpg_quality=90)
            text = page.get_text().strip()
            seen = local_vision.describe(base64.b64encode(image.read_bytes()).decode(), second_reading.PROMPT)
            lines += [f"## Slide {number}", f"![Slide {number}](<{assets.name}/{image.name}>)", ""]
            if text:
                lines += ["**Text from the PDF (exact):**", "", text, ""]
            lines += ["**Reading of the slide:**", "", f"{seen} _(read by local)_"]
            if second_reading.needed(seen):
                lines.append(second_reading.block(str(image), second_reading.PROMPT))
            lines.append("")
    md.write_text("\n".join(lines), encoding="utf-8")
    return md


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    source, target = Path(sys.argv[1]), Path(sys.argv[2])
    for pdf in sorted(source.rglob("*.pdf")):
        if pdf.stat().st_file_attributes & 0x400000:
            print("cloud only, skipped:", pdf.name, flush=True)
            continue
        print("done", convert(pdf, target).name, flush=True)
