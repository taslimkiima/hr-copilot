"""Split a regulation into one chunk per Pasal, keeping its place in the structure.

Indonesian regulations follow a fixed hierarchy (UU 12/2011):
BAB -> Bagian -> Paragraf -> Pasal -> ayat. A Pasal is the unit people cite,
so it is the natural chunk. Each chunk keeps the BAB and Bagian it belongs to,
the pages it spans, and whether it comes from the body (batang tubuh) or from
the elucidation (penjelasan), which repeats the Pasal numbers.

Amending regulations (e.g. PP 49/2025 amending PP 36/2021) contain the new text
of the Pasal they change, each preceded by an instruction such as
"6. Ketentuan ayat (1) Pasal 25 diubah sehingga berbunyi sebagai berikut:".
That instruction is moved onto the chunk it introduces.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
import re

from .pdf_text import PageText

PASAL = re.compile(r"^Pasal (\d{1,3}[A-Z]?|[IVX]+)$")
BAB = re.compile(r"^BAB ([IVXLC]+)$")
BAGIAN = re.compile(r"^B[a-z]g[a-z]{1,2}n (Ke\w+)$", re.I)  # OCR: "Bogian", "Bagran"
PARAGRAF = re.compile(r"^Paragraf (\d+)$", re.I)
PENJELASAN = re.compile(r"^PENJELASAN$|^PENJELASAN\s+ATAS\b", re.I)
AYAT = re.compile(r"(?<!ayat)\s(?=\(\d{1,2}\) )")  # "ayat (1)" is a reference, not a new ayat
INSTRUCTION = re.compile(
    r"\s(\d{1,3}\.\s+(?:Ketentuan|Di antara|Pasal \S+ dihapus|BAB|Bab)\b[^.]*?"
    r"(?:sebagai berikut|berbunyi)\s*:?)\s*$"
)

MAX_CHARS = 3000

_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def roman_to_int(s: str) -> int:
    total = 0
    for a, b in zip(s, s[1:] + " "):
        v = _ROMAN[a]
        total += -v if b != " " and _ROMAN[b] > v else v
    return total


def int_to_roman(n: int) -> str:
    out = ""
    for v, r in ((100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out, n = out + r, n - v
    return out


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    section: str              # "pembukaan" | "batang_tubuh" | "penjelasan"
    pasal: str | None
    bab: str | None
    bab_title: str | None
    bagian: str | None
    page_start: int
    page_end: int
    text: str
    context: str = ""         # human-readable location, prepended before embedding
    amendment_instruction: str | None = None
    part: int | None = None   # set when a long Pasal is split by ayat
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _join(lines: list[str]) -> str:
    text = " ".join(lines)
    text = re.sub(r"(\w)- (\w)", r"\1-\2", text)  # "sekurang- kurangnya" -> "sekurang-kurangnya"
    text = re.sub(r"\s+", " ", text).strip()
    return AYAT.sub("\n", text)                    # one ayat per line


# Where a long block without ayat can still be cut: before a numbered or lettered item.
_ITEM_BREAK = re.compile(r"(?<=[;.:])\s(?=(?:\d{1,3}|[a-z])\. )")
_BOILERPLATE_TAIL = re.compile(r"\s*TAMBAHAN LEMBARAN NEGARA.*$", re.S)
_FILLER_WORDS = {"cukup", "jelas", "angka", "huruf", "ayat", "dihapus", "pasal"}


def _has_substance(text: str, min_words: int = 4) -> bool:
    """False for elucidation chunks that are only "Cukup jelas." plus OCR debris."""
    words = [w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in _FILLER_WORDS]
    return len(words) >= min_words


def _pack(pieces: list[str], max_chars: int, sep: str) -> list[str]:
    parts, current = [], ""
    for piece in pieces:
        if current and len(current) + len(piece) + 1 > max_chars:
            parts.append(current)
            current = piece
        else:
            current = f"{current}{sep}{piece}" if current else piece
    if current:
        parts.append(current)
    return parts


def _split_long(text: str, max_chars: int) -> list[str]:
    """Split by ayat first, then by list items, never mid-sentence."""
    if len(text) <= max_chars:
        return [text]
    out = []
    for part in _pack(text.split("\n"), max_chars, "\n"):
        if len(part) <= max_chars:
            out.append(part)
        else:
            out.extend(_pack(_ITEM_BREAK.split(part), max_chars, " "))
    return out


def _pasal_value(label: str) -> int | None:
    m = re.match(r"(\d+)", label)
    return int(m.group(1)) if m else None


def _plausible_next(label: str, last: str | None, ordered: bool) -> bool:
    """Accept a Pasal heading only if it moves forward; rejects stray references like "Pasal 264"."""
    if not ordered or last is None:
        return True
    new, old = _pasal_value(label), _pasal_value(last)
    if new is None or old is None:  # roman numerals in amending regulations
        return True
    if new == old:                  # inserted Pasal: 35 -> 35A
        return label != last
    return old < new <= old + 20


def _fix_inserted_letter(label: str, last: str | None) -> str:
    """OCR reads the inserted "Pasal 35I" as "351": after 35H the next heading is 35I, not 351."""
    if last and (m := re.fullmatch(r"(\d+)([A-Z])", last)) and m.group(2) == "H" and label == m.group(1) + "1":
        return m.group(1) + "I"
    return label


def chunk_document(pages: list[PageText], doc: dict, max_chars: int = MAX_CHARS) -> list[Chunk]:
    doc_label = f"{doc['type']} {doc['number']}/{doc['year']} tentang {doc['title']}"
    section = "pembukaan"
    bab = bab_title = bagian = None
    pasal: str | None = None       # Pasal the current text belongs to (None between headings)
    last_pasal: str | None = None  # last accepted Pasal, for the ordering check
    buf: list[str] = []
    start_page = pages[0].page if pages else 1
    expect_title: str | None = None  # "bab" or "bagian" while waiting for a heading's title line
    raw_chunks: list[dict] = []
    # An amending regulation lists only the Pasal it changes, out of order.
    ordered = not doc.get("amends")

    def flush(end_page: int) -> None:
        if buf:
            raw_chunks.append(dict(section=section, pasal=pasal, bab=bab, bab_title=bab_title,
                                   bagian=bagian, page_start=start_page, page_end=end_page,
                                   text=_join(buf)))

    for page in pages:
        for line in page.lines:
            if PENJELASAN.match(line) and section != "penjelasan":
                flush(page.page)
                section, pasal, last_pasal, bab, bab_title, bagian = "penjelasan", None, None, None, None, None
                buf, start_page = [line], page.page
                continue
            if (m := PASAL.match(line)) and _plausible_next(
                    label := _fix_inserted_letter(m.group(1), last_pasal), last_pasal, ordered):
                flush(page.page)
                if section == "pembukaan":
                    section = "batang_tubuh"
                pasal = last_pasal = label
                buf, start_page, expect_title = [], page.page, None
                continue
            # BAB I comes before Pasal 1, so a BAB heading also ends the preamble.
            if section != "penjelasan" and (m := BAB.match(line)):
                flush(page.page)
                section = "batang_tubuh"
                # BAB numbers always rise by one; OCR sometimes drops a letter ("XVIII" read as "XVII").
                number = roman_to_int(m.group(1))
                if bab and number != roman_to_int(bab) + 1:
                    number = roman_to_int(bab) + 1
                bab, bab_title, bagian, pasal = int_to_roman(number), "", None, None
                buf, start_page, expect_title = [], page.page, "bab"
                continue
            if section == "batang_tubuh" and (m := BAGIAN.match(line)):
                bagian, expect_title = m.group(1), "bagian"
                continue
            if section == "batang_tubuh" and PARAGRAF.match(line):
                expect_title = "paragraf"
                continue
            # Title lines directly under a heading. BAB titles are upper case and may wrap.
            if expect_title == "bab" and line.isupper():
                bab_title = f"{bab_title} {line}".strip()
                continue
            if expect_title in ("bagian", "paragraf"):
                if expect_title == "bagian":
                    bagian = f"{bagian} - {line}"
                expect_title = None
                continue
            expect_title = None
            buf.append(line)
        last_page = page.page
    if pages:
        flush(last_page)

    # Move amendment instructions from the end of one chunk onto the next.
    pending: str | None = None
    for rc in raw_chunks:
        rc["amendment_instruction"] = pending
        pending = None
        if m := INSTRUCTION.search(rc["text"]):
            pending = m.group(1)
            rc["text"] = rc["text"][: m.start()].rstrip()

    chunks: list[Chunk] = []
    seen: dict[str, int] = {}
    for rc in raw_chunks:
        rc["text"] = _BOILERPLATE_TAIL.sub("", rc["text"]).strip()
        # "Cukup jelas." and OCR debris add nothing for retrieval and only compete with real text.
        # A Pasal in the body is always kept, however short ("Pemberi Kerja dilarang mempekerjakan Anak.").
        is_body_pasal = rc["section"] == "batang_tubuh" and rc["pasal"]
        if not rc["text"] or (not is_body_pasal and not _has_substance(rc["text"])):
            continue
        where = [doc_label]
        if rc["section"] == "penjelasan":
            where.append("Penjelasan")
        if rc["bab"]:
            where.append(f"BAB {rc['bab']} {rc['bab_title'] or ''}".strip())
        if rc["bagian"]:
            where.append(f"Bagian {rc['bagian']}")
        if rc["pasal"]:
            where.append(f"Pasal {rc['pasal']}")
        base_id = f"{doc['id']}:{rc['section']}:" + (f"pasal-{rc['pasal']}" if rc["pasal"] else "intro")
        n = seen.get(base_id, 0)
        seen[base_id] = n + 1
        if n:
            base_id += f"~{n + 1}"
        parts = _split_long(rc["text"], max_chars)
        for k, part_text in enumerate(parts, start=1):
            chunks.append(Chunk(
                chunk_id=base_id + (f"#{k}" if len(parts) > 1 else ""),
                doc_id=doc["id"],
                section=rc["section"],
                pasal=rc["pasal"],
                bab=rc["bab"],
                bab_title=rc["bab_title"],
                bagian=rc["bagian"],
                page_start=rc["page_start"],
                page_end=rc["page_end"],
                text=part_text,
                context=" > ".join(where),
                amendment_instruction=rc["amendment_instruction"],
                part=k if len(parts) > 1 else None,
                meta={"status": doc.get("status"), "year": doc["year"], "type": doc["type"],
                      "amends": doc.get("amends", [])},
            ))
    return chunks
