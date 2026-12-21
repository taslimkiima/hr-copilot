"""HTTP API for HR Copilot.

    uvicorn api.main:app --port 8000

POST /api/ask runs retrieval and, when Claude credentials exist and use_llm is true, a cited answer.
Without credentials it still returns the retrieved Pasal, with answer = null and a notice.
"""

from __future__ import annotations

import os
import threading
import time

import anthropic
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from hrcopilot.generate import MissingCredentials, answer, load_doc_meta, with_hierarchy_context
from hrcopilot.pipeline import retrieve
from hrcopilot.retrieve import Hit, connect

EXAMPLES = [
    "Berapa lama maksimal kontrak PKWT dan berapa kali boleh diperpanjang?",
    "Berapa jam maksimal lembur per hari dan per minggu?",
    "Apa hak karyawan yang resign atas kemauan sendiri?",
    "Bagaimana rumus penyesuaian upah minimum?",
    "Apakah pengusaha boleh membayar upah di bawah upah minimum?",
    "Kapan paling lambat THR keagamaan harus dibayarkan?",
]

CORPUS = ["UU 27/2026", "PP 35/2021", "PP 36/2021", "PP 51/2023", "PP 49/2025", "PP 37/2021"]

app = FastAPI(title="HR Copilot API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("HRCOPILOT_CORS_ORIGINS", "http://localhost:3000").split(","),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

# The embedding model and reranker use most of the CPU and a good share of memory on an 8 GB
# laptop, so questions are answered one at a time.
_lock = threading.Lock()


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    k: int = Field(default=8, ge=4, le=12)
    use_llm: bool = True


class Source(BaseModel):
    citation: str
    context: str
    text: str
    page_start: int
    amendment_instruction: str | None
    added_for_hierarchy: bool


class CitationOut(BaseModel):
    number: int
    title: str
    cited_text: str


class AskResponse(BaseModel):
    question: str
    answer: str | None
    citations: list[CitationOut]
    sources: list[Source]
    notice: str | None = None
    model: str | None = None
    usage: dict = {}
    seconds: float


def _source(h: Hit) -> Source:
    return Source(citation=h.citation, context=h.context, text=h.text, page_start=h.page_start,
                  amendment_instruction=h.amendment_instruction, added_for_hierarchy="hierarchy" in h.ranks)


@app.get("/api/health")
def health() -> dict:
    with connect() as conn:
        n = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
    return {"status": "ok", "chunks": n}


@app.get("/api/meta")
def meta() -> dict:
    return {"examples": EXAMPLES, "corpus": CORPUS}


@app.post("/api/ask", response_model=AskResponse)
def ask(req: AskRequest) -> AskResponse:
    t0 = time.time()
    with _lock:
        with connect() as conn:
            hits = with_hierarchy_context(conn, retrieve(conn, req.question, k=req.k, min_uu=2))
            doc_meta = load_doc_meta(conn)

        text, citations, notice, model, usage = None, [], None, None, {}
        if req.use_llm:
            try:
                result = answer(req.question, hits, doc_meta)
                text, model, usage = result.text, result.model, result.usage
                citations = [CitationOut(number=c.number, title=c.title, cited_text=" ".join(c.cited_text.split()))
                             for c in result.citations]
            except (MissingCredentials, anthropic.AuthenticationError):
                notice = ("Kredensial Claude API belum ada, jadi hanya Pasal hasil pencarian yang ditampilkan. "
                          "Jalankan `ant auth login` atau set ANTHROPIC_API_KEY di server.")
            except anthropic.RateLimitError:
                notice = "Batas pemakaian Claude API tercapai. Coba lagi nanti."
            except anthropic.APIConnectionError:
                notice = "Tidak bisa terhubung ke Claude API."
            except anthropic.APIStatusError as e:
                raise HTTPException(502, f"Claude API error {e.status_code}") from e

    return AskResponse(question=req.question, answer=text, citations=citations,
                       sources=[_source(h) for h in hits], notice=notice, model=model, usage=usage,
                       seconds=round(time.time() - t0, 1))
