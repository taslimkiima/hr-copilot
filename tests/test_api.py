from contextlib import contextmanager

from fastapi.testclient import TestClient

import api.main as api
from hrcopilot.generate import Answer, Citation, MissingCredentials
from hrcopilot.retrieve import Hit


def _hit(pasal, ranks=None):
    return Hit(f"uu-27-2026:batang_tubuh:pasal-{pasal}", "uu-27-2026", "batang_tubuh", pasal,
               f"UU 27/2026 > Pasal {pasal}", "(2) paling lama 2 (dua) tahun", 37, 37, None, 0.9, ranks or {})


@contextmanager
def _fake_conn():
    yield None


def _patch(monkeypatch, answer_fn):
    monkeypatch.setattr(api, "connect", _fake_conn)
    monkeypatch.setattr(api, "retrieve", lambda conn, q, k, min_uu: [_hit("82")])
    monkeypatch.setattr(api, "with_hierarchy_context", lambda conn, hits: hits + [_hit("310", {"hierarchy": 1})])
    monkeypatch.setattr(api, "load_doc_meta", lambda conn: {})
    monkeypatch.setattr(api, "answer", answer_fn)
    return TestClient(api.app)


def test_ask_returns_answer_citations_and_sources(monkeypatch):
    def fake_answer(q, hits, meta):
        return Answer("Paling lama 2 tahun.[1]", [Citation(1, "UU 27/2026 Pasal 82", "paling lama\n2 tahun")],
                      hits, "end_turn", "claude-opus-5-5", {"input_tokens": 10, "output_tokens": 5})
    r = _patch(monkeypatch, fake_answer).post("/api/ask", json={"question": "Berapa lama PKWT?"})
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "Paling lama 2 tahun.[1]"
    assert body["citations"][0] == {"number": 1, "title": "UU 27/2026 Pasal 82", "cited_text": "paling lama 2 tahun"}
    assert [s["citation"] for s in body["sources"]] == ["UU 27/2026 Pasal 82", "UU 27/2026 Pasal 310"]
    assert [s["added_for_hierarchy"] for s in body["sources"]] == [False, True]


def test_ask_without_credentials_still_returns_sources(monkeypatch):
    def no_creds(q, hits, meta):
        raise MissingCredentials("no auth")
    body = _patch(monkeypatch, no_creds).post("/api/ask", json={"question": "Berapa lama PKWT?"}).json()
    assert body["answer"] is None and "ant auth login" in body["notice"]
    assert len(body["sources"]) == 2


def test_ask_validates_input(monkeypatch):
    client = _patch(monkeypatch, None)
    assert client.post("/api/ask", json={"question": "a"}).status_code == 422
    assert client.post("/api/ask", json={"question": "Berapa lama PKWT?", "k": 50}).status_code == 422
