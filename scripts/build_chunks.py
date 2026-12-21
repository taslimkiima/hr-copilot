"""Parse every PDF in data/raw/ into Pasal-level chunks at data/processed/chunks.jsonl."""

from collections import Counter
import json
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hrcopilot.ingest.chunker import chunk_document  # noqa: E402
from hrcopilot.ingest.pdf_text import extract_pages, ocr_sidecar, text_layer_ratio  # noqa: E402
from hrcopilot.ingest.versions import mark_superseded  # noqa: E402

RAW_DIR = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed" / "chunks.jsonl"


def main() -> None:
    docs = yaml.safe_load((ROOT / "data" / "sources.yaml").read_text(encoding="utf-8"))["documents"]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    for doc in docs:
        pdf = RAW_DIR / f"{doc['id']}.pdf"
        if not pdf.exists():
            print(f"missing {pdf.name}: run scripts/download.py first")
            continue
        ratio = text_layer_ratio(str(pdf))
        if ratio < 0.5 and not ocr_sidecar(str(pdf)).exists():
            print(f"skip    {doc['id']}: only {ratio:.0%} of pages have text "
                  f"(run scripts/ocr_pdf.py {doc['id']})")
            continue
        chunks = chunk_document(extract_pages(str(pdf)), doc)
        rows += [c.to_dict() for c in chunks]
        sections = Counter(c.section for c in chunks)
        pasal_count = len({c.pasal for c in chunks if c.section == "batang_tubuh" and c.pasal})
        print(f"ok      {doc['id']}: {len(chunks)} chunks, {pasal_count} pasal, {dict(sections)}")

    marked = mark_superseded(rows, docs)
    by_amender = Counter(r["superseded_by"] for r in rows if r["superseded_by"])
    print(f"\n{marked} chunks replaced by a later amendment: {dict(by_amender)}")
    with OUT.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{len(rows)} chunks -> {OUT.relative_to(ROOT)}")

if __name__ == "__main__":
    main()
