"""Extract text from regulation PDFs and strip page furniture.

The JDIH PDFs are scans with an OCR text layer, so the text is noisy:
page headers ("PRESIDEN / REPUBLIK INDONESIA"), page numbers ("- 11-"),
archive codes ("SK No 031793 A"), catchwords that repeat the first word of
the next page ("e. bahwa . . ."), and OCR slips such as "Pasal25" or "(21".
This module removes the furniture and repairs the structural tokens the
chunker relies on. It does not try to fix OCR errors inside the prose.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re

import pymupdf

# Lines that are page furniture, not content.
_FURNITURE = [
    re.compile(r"^SK\s*No\.?\s*\d+\s*[A-Z]?$", re.I),          # archive code
    re.compile(r"^-?\s*\d{1,3}\s*-?$"),                          # page number "- 11-"
    re.compile(r"^\d{4},\s*No\.?\s*\d+$", re.I),                 # "2021, No.47"
    re.compile(r"^(SALINAN|PRES\s*I\s*DEN\S*|PRESIDE\S*)$", re.I),
    re.compile(r"^RE\S{0,4}\s*(LIK|UK|BLIK)(\s.*)?IND\S*$", re.I),  # "REPUBLIK INDONESIA" and OCR variants
    re.compile(r"^www\.\S+$", re.I),
]
# Catchword at the bottom of a page: "e. bahwa . . .", "(3) Indeks . .", "BABII ..."
_CATCHWORD = re.compile(r"(\.\s*){2,}\.?$|…$")


@dataclass
class PageText:
    page: int  # 1-based page number in the PDF
    lines: list[str]


def _is_furniture(line: str) -> bool:
    return any(p.match(line) for p in _FURNITURE)


# OCR renders "Pasal" as "PasaJ", "Pasd", "Pasa7", "PaseJ", "PasaT" ...
_PASAL_WORD = r"Pas(?:al|aJ|a7|aT|a1|aI|a\||eJ|el|d)"
# ... and digits as letters: "T4" = 74, "L72" = 172, "2TO" = 270, "24l" = 241.
_DIGIT_LIKE = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "L": "1", "T": "7", "|": "1"})


def _pasal_number(raw: str) -> str | None:
    """Turn an OCR'd Pasal number into e.g. "224" or "35I" (inserted Pasal keep their letter)."""
    suffix = ""
    if len(raw) > 1 and raw[-1] in "ABCDEFGHIJK" and raw[-2].isdigit():
        raw, suffix = raw[:-1], raw[-1]
    digits = raw.translate(_DIGIT_LIKE)
    return digits + suffix if digits.isdigit() else None


def fix_structural_tokens(line: str) -> str:
    """Repair OCR slips in the tokens that mark a document's structure."""
    s = line
    # Roman "Pasal I" / "Pasal II" used by amending regulations
    if m := re.match(_PASAL_WORD + r"\s+([IVX]{1,4})$", s):
        return f"Pasal {m.group(1)}"
    # "Pasal25", "PasaJ22", "Pasd24l", "Pasal T4" -> "Pasal 25", "Pasal 22", "Pasal 241", "Pasal 74"
    if m := re.match(_PASAL_WORD + r"\s*([0-9OoIlLT|][0-9OoIlLT| ]{0,5}[A-K]?)$", s):
        if (num := _pasal_number(m.group(1).replace(" ", ""))) is not None:
            return f"Pasal {num}"
    # "BABII", "BAB  IV" -> "BAB II"
    # "BABII", "BAB xI" -> "BAB II", "BAB XI"
    s = re.sub(r"^BAB\s*([IVXLCivxlc]+)$", lambda m: f"BAB {m.group(1).upper()}", s)
    # Ayat markers at line start: "(21" -> "(2)", "( 1)" -> "(1)", "(1) )" -> "(1)"
    s = re.sub(r"^\(\s*(\d{1,2})\s*\)\s*\)\s*", r"(\1) ", s)
    # A closing ")" read as "1"/"l": "(21 Pemberian" -> "(2) Pemberian", "(2l" -> "(2)"
    s = re.sub(r"^\(\s*(\d)\s*[1lI|](?=\s|$)\s*", r"(\1) ", s)
    # Stray spaces: "( 1)" -> "(1)", "(10 )" -> "(10)"
    s = re.sub(r"^\(\s*(\d{1,2})\s*\)\s*", r"(\1) ", s)
    return s.rstrip()


def ocr_sidecar(pdf_path: str) -> Path:
    """Where scripts/ocr_pdf.py stores OCR lines for a scanned PDF."""
    p = Path(pdf_path)
    return p.with_name(p.stem + ".ocr.json")


def _clean_page(raw: list[str], page_no: int) -> PageText:
    lines = [ln.strip() for ln in raw]
    lines = [ln for ln in lines if ln and not _is_furniture(ln)]
    # Drop the bottom-of-page catchword that repeats the next page's start.
    if lines and _CATCHWORD.search(lines[-1]) and len(lines[-1]) < 60:
        lines.pop()
    return PageText(page=page_no, lines=[fix_structural_tokens(ln) for ln in lines])


def extract_pages(pdf_path: str) -> list[PageText]:
    """Page lines from the PDF text layer, or from the OCR sidecar when one exists."""
    sidecar = ocr_sidecar(pdf_path)
    if sidecar.exists():
        data = json.loads(sidecar.read_text(encoding="utf-8"))
        return [_clean_page(lines, i + 1) for i, lines in enumerate(data["pages"])]
    with pymupdf.open(pdf_path) as doc:
        return [_clean_page(page.get_text().splitlines(), i + 1) for i, page in enumerate(doc)]


def text_layer_ratio(pdf_path: str, min_chars: int = 50) -> float:
    """Share of pages with a usable text layer; low values mean OCR is needed."""
    with pymupdf.open(pdf_path) as doc:
        ok = sum(1 for p in doc if len(p.get_text().strip()) >= min_chars)
        return ok / max(len(doc), 1)
