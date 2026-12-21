from hrcopilot.ingest.chunker import _fix_inserted_letter
from hrcopilot.ingest.versions import mark_superseded

DOCS = [
    {"id": "pp-36-2021", "year": 2021, "number": 36, "amends": []},
    {"id": "pp-51-2023", "year": 2023, "number": 51, "amends": ["pp-36-2021"]},
    {"id": "pp-49-2025", "year": 2025, "number": 49, "amends": ["pp-36-2021"]},
]


def _c(doc, pasal, section="batang_tubuh"):
    return {"doc_id": doc, "pasal": pasal, "section": section}


def test_newest_amendment_wins_and_older_versions_are_marked():
    chunks = [_c("pp-36-2021", "26"), _c("pp-36-2021", "26", "penjelasan"), _c("pp-36-2021", "23"),
              _c("pp-51-2023", "26"), _c("pp-51-2023", "26A"), _c("pp-51-2023", "I"),
              _c("pp-49-2025", "26")]
    assert mark_superseded(chunks, DOCS) == 3
    marks = [c["superseded_by"] for c in chunks]
    assert marks == ["pp-49-2025", "pp-49-2025", None, "pp-49-2025", None, None, None]


def test_pasal_changed_only_by_the_first_amendment():
    chunks = [_c("pp-36-2021", "31"), _c("pp-51-2023", "31"), _c("pp-49-2025", "26")]
    mark_superseded(chunks, DOCS)
    assert [c["superseded_by"] for c in chunks] == ["pp-51-2023", None, None]


def test_inserted_letter_i_read_as_one():
    assert _fix_inserted_letter("351", "35H") == "35I"
    assert _fix_inserted_letter("36", "35H") == "36"
    assert _fix_inserted_letter("351", "350") == "351"
