"""OCR a scanned PDF that has no text layer, writing data/raw/<id>.ocr.json next to it.

PP 36/2021 on JDIH BPK is a scan without a text layer. RapidOCR (ONNX, CPU) reads each page at
200 dpi; detected words are grouped into visual lines by their vertical position, so headings such
as "Pasal 17" stay on their own line for the chunker. pdf_text.extract_pages() uses this file when
it exists.

    python scripts/ocr_pdf.py pp-36-2021
"""

import json
from pathlib import Path
import sys
import time

import numpy as np
import pymupdf
from rapidocr_onnxruntime import RapidOCR

ROOT = Path(__file__).resolve().parents[1]
DPI = 200


def group_lines(result) -> list[str]:
    """RapidOCR boxes -> text lines, top to bottom, words left to right."""
    words = []
    for box, text, _conf in result or []:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        words.append(((min(ys) + max(ys)) / 2, max(ys) - min(ys), min(xs), text.strip()))
    words.sort()
    lines: list[list] = []
    for y, h, x, text in words:
        if lines and abs(y - lines[-1][0]) < 0.5 * max(h, lines[-1][1]):
            lines[-1][2].append((x, text))
        else:
            lines.append([y, h, [(x, text)]])
    return [" ".join(t for _, t in sorted(parts)) for _, _, parts in lines]


def main() -> None:
    doc_id = sys.argv[1]
    pdf = ROOT / "data" / "raw" / f"{doc_id}.pdf"
    out = pdf.with_suffix(".ocr.json")
    ocr = RapidOCR()
    pages = []
    t0 = time.time()
    with pymupdf.open(pdf) as doc:
        for i, page in enumerate(doc):
            pix = page.get_pixmap(dpi=DPI)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w, pix.n)[:, :, :3]
            result, _ = ocr(img)
            pages.append(group_lines(result))
            print(f"page {i + 1}/{len(doc)}: {len(pages[-1])} lines ({time.time() - t0:.0f}s)", flush=True)
    out.write_text(json.dumps({"engine": "rapidocr_onnxruntime", "dpi": DPI, "pages": pages},
                              ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"Wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
