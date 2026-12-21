"""Answer an HR question from retrieved Pasal, with citations, using the Claude API.

Each retrieved Pasal is sent as its own document block with citations enabled, so every sentence
of the answer carries the exact text it relies on (`cited_text`) and the Pasal it came from.

Conflicts between rules are resolved in the prompt with the hierarchy the regulations themselves
set: a UU prevails over a PP (lex superior), a later amendment over an earlier text (lex posterior),
and UU 27/2026 Pasal 310 keeps older implementing regulations in force only where they do not
contradict it. When a PP is in context, Pasal 310 is added so the answer can cite it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import anthropic

from .config import ANSWER_EFFORT, ANSWER_MODEL
from .retrieve import Hit

SYSTEM_PROMPT = """\
Kamu adalah HR Copilot, asisten untuk tim HR di Indonesia yang menjawab pertanyaan tentang peraturan \
ketenagakerjaan. Jawab hanya berdasarkan dokumen peraturan yang diberikan dalam pesan pengguna. \
Setiap dokumen adalah satu Pasal; judulnya menyebut peraturan dan nomor Pasal, dan konteksnya menyebut \
jenis peraturan, tahun, dan statusnya.

Cara menjawab:
- Jawab dalam bahasa Indonesia yang jelas untuk staf HR. Mulai dengan jawaban langsung dalam satu atau \
dua kalimat, lalu rincian yang diperlukan (angka, syarat, pengecualian).
- Dasarkan setiap pernyataan pada teks dokumen dan sebutkan Pasal dan ayatnya, misalnya \
"UU 27/2026 Pasal 82 ayat (2)".
- Teks dokumen berasal dari OCR dan bisa memuat salah ketik seperti "(21" untuk "(2)" atau "tqjuh" untuk \
"tujuh". Baca maksudnya, dan tulis angka dan istilah dengan benar dalam jawabanmu.

Jika dokumen saling bertentangan:
- Undang-Undang (UU) mengalahkan Peraturan Pemerintah (PP).
- Peraturan yang lebih baru mengalahkan yang lebih lama, dan perubahan terakhir sebuah PP menggantikan \
bunyi sebelumnya.
- UU 27/2026 Pasal 310 menyatakan peraturan pelaksanaan UU lama tetap berlaku sepanjang tidak \
bertentangan dengan UU 27/2026.
Jika kamu menemukan pertentangan, sebutkan aturan mana yang berlaku dan aturan mana yang tidak lagi \
berlaku beserta alasannya, supaya staf HR tidak memakai aturan yang usang.

Jika dokumen tidak memuat jawabannya, katakan dengan jelas bahwa informasi itu tidak ditemukan dalam \
peraturan yang tersedia. Jangan menjawab dari pengetahuan umum, jangan menebak angka, dan jangan \
mengarang nomor Pasal. Kamu boleh menyebut jenis peraturan yang mungkin mengaturnya.

Akhiri dengan satu kalimat pendek bahwa jawaban ini bukan nasihat hukum."""

PASAL_310_ID = "uu-27-2026:batang_tubuh:pasal-310"
MAX_TOKENS = 16000


@dataclass
class Citation:
    number: int           # [n] marker in the rendered answer
    title: str            # e.g. "UU 27/2026 Pasal 82"
    cited_text: str


@dataclass
class Answer:
    text: str                                  # answer with [n] markers after cited sentences
    citations: list[Citation] = field(default_factory=list)
    sources: list[Hit] = field(default_factory=list)
    stop_reason: str | None = None
    model: str | None = None
    usage: dict = field(default_factory=dict)


def _doc_title(hit: Hit) -> str:
    return hit.citation


def _doc_context(hit: Hit, doc_meta: dict) -> str:
    meta = doc_meta.get(hit.doc_id, {})
    parts = [f"Lokasi: {hit.context}", f"Jenis: {meta.get('type', '?')}", f"Tahun: {meta.get('year', '?')}",
             f"Status: {meta.get('status', '?')}"]
    if meta.get("amends"):
        parts.append(f"Mengubah: {', '.join(meta['amends'])}")
    if meta.get("amended_by"):
        parts.append(f"Diubah oleh: {', '.join(meta['amended_by'])}")
    if hit.amendment_instruction:
        parts.append(f"Instruksi perubahan: {hit.amendment_instruction}")
    if hit.section == "penjelasan":
        parts.append("Bagian: Penjelasan (tafsiran resmi, bukan norma)")
    return "\n".join(parts)


def build_documents(hits: list[Hit], doc_meta: dict) -> list[dict]:
    return [
        {
            "type": "document",
            "source": {"type": "text", "media_type": "text/plain", "data": hit.text},
            "title": _doc_title(hit),
            "context": _doc_context(hit, doc_meta),
            "citations": {"enabled": True},
        }
        for hit in hits
    ]


def with_hierarchy_context(conn, hits: list[Hit]) -> list[Hit]:
    """Add UU 27/2026 Pasal 310 when a PP is in context, so conflict resolution can be cited."""
    if not any(h.doc_id.startswith("pp-") for h in hits) or any(h.chunk_id == PASAL_310_ID for h in hits):
        return hits
    row = conn.execute(
        """SELECT chunk_id, doc_id, section, pasal, context, text, page_start, page_end, amendment_instruction
           FROM chunks WHERE chunk_id = %s""", [PASAL_310_ID]).fetchone()
    return hits + [Hit(*row, score=0.0, ranks={"hierarchy": 1})] if row else hits


def load_doc_meta(conn) -> dict:
    rows = conn.execute("SELECT id, type, year, status, amends, amended_by FROM documents").fetchall()
    return {r[0]: {"type": r[1], "year": r[2], "status": r[3], "amends": r[4], "amended_by": r[5]} for r in rows}


def render(content) -> tuple[str, list[Citation]]:
    """Join text blocks, putting [n] after each cited span; one number per distinct source passage."""
    out, citations, seen = [], [], {}
    for block in content:
        if block.type != "text":
            continue
        out.append(block.text)
        markers = []
        for c in block.citations or []:
            key = (c.document_title, c.cited_text)
            if key not in seen:
                seen[key] = len(citations) + 1
                citations.append(Citation(seen[key], c.document_title or "?", c.cited_text))
            if f"[{seen[key]}]" not in markers:
                markers.append(f"[{seen[key]}]")
        if markers:
            out.append("".join(markers))
    return "".join(out).strip(), citations


class MissingCredentials(RuntimeError):
    """No Claude API credentials were found (no API key, no `ant auth login` profile)."""


def _create(client: anthropic.Anthropic | None, **kwargs):
    client = client or anthropic.Anthropic()
    try:
        return client.beta.messages.create(**kwargs)
    except TypeError as e:
        # The SDK raises TypeError at request time when it finds no credentials at all.
        if "authentication" in str(e).lower():
            raise MissingCredentials(str(e)) from e
        raise


def answer(question: str, hits: list[Hit], doc_meta: dict, client: anthropic.Anthropic | None = None,
           model: str = ANSWER_MODEL, effort: str = ANSWER_EFFORT) -> Answer:
    content = build_documents(hits, doc_meta) + [{"type": "text", "text": f"Pertanyaan: {question}"}]
    response = _create(
        client,
        model=model,
        max_tokens=MAX_TOKENS,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": content}],
        output_config={"effort": effort},
        # If the model declines on policy grounds, the API retries on its default fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        return Answer("Permintaan ini tidak dapat dijawab.", sources=hits, stop_reason="refusal",
                      model=response.model)
    text, citations = render(response.content)
    if response.stop_reason == "max_tokens":
        text += "\n\n(Jawaban terpotong karena batas panjang.)"
    usage = {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens}
    return Answer(text, citations, hits, response.stop_reason, response.model, usage)


def answer_without_retrieval(question: str, client: anthropic.Anthropic | None = None,
                             model: str = ANSWER_MODEL, effort: str = ANSWER_EFFORT) -> str:
    """Baseline for evaluation: the same model answering from its own knowledge, no documents."""
    response = _create(
        client,
        model=model,
        max_tokens=MAX_TOKENS,
        system=("Kamu adalah asisten untuk tim HR di Indonesia. Jawab pertanyaan tentang peraturan "
                "ketenagakerjaan Indonesia yang berlaku, dalam bahasa Indonesia, dan sebutkan dasar "
                "hukumnya (peraturan dan Pasal)."),
        messages=[{"role": "user", "content": question}],
        output_config={"effort": effort},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    return "".join(b.text for b in response.content if b.type == "text").strip()
