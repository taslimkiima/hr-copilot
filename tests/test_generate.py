from types import SimpleNamespace as NS

import pytest

from hrcopilot.generate import MissingCredentials, answer, build_documents, render
from hrcopilot.retrieve import Hit

META = {"uu-27-2026": {"type": "UU", "year": 2026, "status": "berlaku", "amends": [], "amended_by": []},
        "pp-49-2025": {"type": "PP", "year": 2025, "status": "berlaku", "amends": ["pp-36-2021"],
                       "amended_by": []}}


def _hit(doc, pasal, text="isi pasal", instruction=None):
    return Hit(f"{doc}:batang_tubuh:pasal-{pasal}", doc, "batang_tubuh", pasal, f"{doc} > Pasal {pasal}",
               text, 1, 1, instruction, 0.0)


def test_build_documents_carries_title_status_and_amendment():
    docs = build_documents([_hit("uu-27-2026", "82", "(2) paling lama 2 tahun"),
                            _hit("pp-49-2025", "26", "alfa 0,50", "7. Ketentuan Pasal 26 diubah")], META)
    assert docs[0]["title"] == "UU 27/2026 Pasal 82"
    assert docs[0]["citations"] == {"enabled": True}
    assert docs[0]["source"]["data"] == "(2) paling lama 2 tahun"
    assert "Status: berlaku" in docs[0]["context"]
    assert "Mengubah: pp-36-2021" in docs[1]["context"]
    assert "Instruksi perubahan: 7. Ketentuan Pasal 26 diubah" in docs[1]["context"]


def _text(text, cites=()):
    return NS(type="text", text=text,
              citations=[NS(document_title=t, cited_text=c) for t, c in cites] or None)


def test_render_numbers_each_source_once():
    content = [
        NS(type="thinking", thinking=""),
        _text("PKWT paling lama 2 tahun", [("UU 27/2026 Pasal 82", "paling lama 2 (dua) tahun")]),
        _text(" dan diperpanjang 2 kali", [("UU 27/2026 Pasal 82", "paling lama 2 (dua) tahun")]),
        _text(". Bukan nasihat hukum."),
    ]
    text, citations = render(content)
    assert text == "PKWT paling lama 2 tahun[1] dan diperpanjang 2 kali[1]. Bukan nasihat hukum."
    assert [(c.number, c.title) for c in citations] == [(1, "UU 27/2026 Pasal 82")]


class FakeClient:
    def __init__(self, response):
        self.calls = []
        self.beta = NS(messages=NS(create=self._create))
        self._response = response

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self._response


def test_answer_sends_documents_then_question_and_renders():
    response = NS(stop_reason="end_turn", model="claude-opus-5-5",
                  usage=NS(input_tokens=1200, output_tokens=150),
                  content=[_text("Paling lama 2 tahun.", [("UU 27/2026 Pasal 82", "paling lama 2 (dua) tahun")])])
    client = FakeClient(response)
    result = answer("Berapa lama PKWT?", [_hit("uu-27-2026", "82")], META, client=client)

    call = client.calls[0]
    blocks = call["messages"][0]["content"]
    assert [b["type"] for b in blocks] == ["document", "text"]
    assert blocks[-1]["text"] == "Pertanyaan: Berapa lama PKWT?"
    assert call["fallbacks"] == "default"
    assert result.text == "Paling lama 2 tahun.[1]"
    assert result.usage == {"input_tokens": 1200, "output_tokens": 150}


def test_answer_handles_refusal():
    client = FakeClient(NS(stop_reason="refusal", model="claude-opus-5-5", content=[]))
    result = answer("?", [_hit("uu-27-2026", "1")], META, client=client)
    assert result.stop_reason == "refusal" and result.citations == []


def test_missing_credentials_is_reported_as_its_own_error():
    class NoAuthClient:
        def __init__(self):
            self.beta = NS(messages=NS(create=self._create))

        def _create(self, **kwargs):
            raise TypeError('"Could not resolve authentication method. Expected one of api_key, ..."')

    with pytest.raises(MissingCredentials):
        answer("Berapa lama PKWT?", [_hit("uu-27-2026", "82")], META, client=NoAuthClient())
