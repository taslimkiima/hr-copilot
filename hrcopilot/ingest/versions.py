"""Pasal-level versioning for amended regulations.

An amending regulation (PP 51/2023, PP 49/2025) restates every Pasal it changes in full
("... sehingga Pasal 26 berbunyi sebagai berikut"), deleted ones included ("Pasal 29 dihapus").
So a numbered Pasal in its body is the new text of the Pasal with the same number in the
regulation it amends. The amendment instructions themselves are often lost to OCR noise, so
the rule relies on Pasal numbers only.

For each amended regulation, the newest amendment that restates Pasal N wins; the original
Pasal N and any older restatement are marked superseded_by that amendment. Elucidation
(Penjelasan) of a replaced Pasal is replaced with it. Article I/II of the amending regulation
(roman numerals) and inserted Pasal such as 26A have no older version.
"""

from __future__ import annotations

import re

_NUMBERED = re.compile(r"^\d+[A-Z]?$")


def mark_superseded(chunks: list[dict], docs: list[dict]) -> int:
    """Set chunk["superseded_by"] in place; return how many chunks were marked."""
    by_id = {d["id"]: d for d in docs}
    restated: dict[str, set[str]] = {}  # amending doc -> Pasal numbers it restates
    for c in chunks:
        if c["section"] == "batang_tubuh" and c["pasal"] and _NUMBERED.match(c["pasal"]):
            if by_id.get(c["doc_id"], {}).get("amends"):
                restated.setdefault(c["doc_id"], set()).add(c["pasal"])

    # (target doc, pasal) -> versions in date order, starting with the target itself
    versions: dict[tuple[str, str], list[str]] = {}
    amenders = sorted(restated, key=lambda d: (by_id[d]["year"], by_id[d]["number"]))
    for amender in amenders:
        for target in by_id[amender]["amends"]:
            for pasal in restated[amender]:
                versions.setdefault((target, pasal), [target]).append(amender)

    marked = 0
    for c in chunks:
        c.setdefault("superseded_by", None)
        if c["section"] not in ("batang_tubuh", "penjelasan") or not c["pasal"]:
            continue
        for (target, pasal), chain in versions.items():
            if c["pasal"] == pasal and c["doc_id"] in chain[:-1]:
                c["superseded_by"] = chain[-1]
                marked += 1
                break
    return marked
