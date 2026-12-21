from pathlib import Path

import pytest
import yaml

from hrcopilot.ingest.chunker import _plausible_next, _split_long, chunk_document
from hrcopilot.ingest.pdf_text import PageText, extract_pages, fix_structural_tokens

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("raw, fixed", [
    ("Pasal25", "Pasal 25"),
    ("PasaJ22", "Pasal 22"),
    ("Pasd24l", "Pasal 241"),
    ("Pasal T4", "Pasal 74"),
    ("Pasal L72", "Pasal 172"),
    ("PasaJ2TO", "Pasal 270"),
    ("Pasa7224", "Pasal 224"),
    ("Pasal 1l 1", "Pasal 111"),
    ("Pasal 35I", "Pasal 35I"),      # inserted Pasal keeps its letter
    ("Pasal II", "Pasal II"),        # roman numeral in amending regulations
    ("BABII", "BAB II"),
    ("(21 Pemberian uang", "(2) Pemberian uang"),
    ("( 1) Upah", "(1) Upah"),
    ("(1) ) Gubernur", "(1) Gubernur"),
    ("Pasal 264,", "Pasal 264,"),    # a reference inside a sentence, not a heading
])
def test_fix_structural_tokens(raw, fixed):
    assert fix_structural_tokens(raw) == fixed


def test_plausible_next_rejects_backward_and_far_jumps():
    assert _plausible_next("12", "11", ordered=True)
    assert _plausible_next("35A", "35", ordered=True)
    assert not _plausible_next("5", "120", ordered=True)
    assert not _plausible_next("264", "40", ordered=True)
    assert _plausible_next("25", "70", ordered=False)  # amending regulations jump around


def test_split_long_keeps_ayat_whole():
    text = "\n".join(f"({i}) " + "kata " * 100 for i in range(1, 8))
    parts = _split_long(text, max_chars=1200)
    assert len(parts) > 1
    assert all(p.startswith("(") for p in parts)


def test_chunker_on_synthetic_document():
    doc = {"id": "pp-1-2099", "type": "PP", "number": 1, "year": 2099, "title": "Contoh"}
    pages = [
        PageText(1, ["PERATURAN PEMERINTAH", "Menimbang: bahwa contoh", "BAB I", "KETENTUAN UMUM",
                     "Pasal 1", "Dalam Peraturan ini yang dimaksud dengan Upah adalah hak."]),
        PageText(2, ["Bagian Kesatu", "Upah Minimum", "Pasal 2", "(1) Upah minimum ditetapkan gubernur.",
                     "(2) Sebagaimana dimaksud pada ayat", "(1) berlaku setahun."]),
        PageText(3, ["PENJELASAN", "Pasal 1", "Cukup jelas.",
                     "Pasal 2", "Yang dimaksud dengan gubernur adalah kepala daerah provinsi tingkat satu."]),
    ]
    chunks = {c.chunk_id: c for c in chunk_document(pages, doc)}
    p2 = chunks["pp-1-2099:batang_tubuh:pasal-2"]
    assert p2.bab == "I" and p2.bab_title == "KETENTUAN UMUM"
    assert p2.bagian == "Kesatu - Upah Minimum"
    assert p2.text.count("\n") == 1  # "ayat (1)" reference did not start a new ayat
    assert "pp-1-2099:penjelasan:pasal-1" not in chunks  # "Cukup jelas." dropped
    assert "pp-1-2099:penjelasan:pasal-2" in chunks


@pytest.mark.skipif(not (ROOT / "data/raw/pp-35-2021.pdf").exists(), reason="run scripts/download.py first")
def test_every_pasal_of_pp_35_is_found():
    docs = yaml.safe_load((ROOT / "data/sources.yaml").read_text(encoding="utf-8"))["documents"]
    doc = next(d for d in docs if d["id"] == "pp-35-2021")
    chunks = chunk_document(extract_pages(str(ROOT / "data/raw/pp-35-2021.pdf")), doc)
    found = {int(c.pasal) for c in chunks if c.section == "batang_tubuh" and c.pasal and c.pasal.isdigit()}
    assert found == set(range(1, 67))


def test_extract_pages_prefers_ocr_sidecar(tmp_path):
    import json
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(b"")  # never opened when a sidecar exists
    pages = [["PRESIDEN", "REPUBLIK INDONESIA", "PasaJ 3", "(1) Upah minimum ..."],
             ["- 2 -", "Pasal 4"]]
    (tmp_path / "scan.ocr.json").write_text(
        json.dumps({"engine": "test", "dpi": 200, "pages": pages}), encoding="utf-8")
    out = extract_pages(str(pdf))
    assert [p.page for p in out] == [1, 2]
    assert "Pasal 3" in out[0].lines
    assert all("PRESIDEN" not in ln for ln in out[0].lines)
    assert out[1].lines == ["Pasal 4"]
