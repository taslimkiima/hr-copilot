# HR Copilot

A retrieval-augmented assistant for Indonesian labor regulations, with clause-level citations.

HR teams ask questions such as "how long can a PKWT contract run?" or "what is a worker owed on termination?".
A general chatbot answers from memory, without pointing to the Pasal it relies on. Its memory may also predate
**UU 27/2026 on Pelindungan Ketenagakerjaan** (in force since 28 October 2026), which revokes UU 13/2003 and the labor
cluster of the Cipta Kerja law. HR Copilot answers only from the regulation texts in its corpus, cites the Pasal
and ayat for every claim, and knows which rules are in force.

> Status: **Stages 1–3 built, with a web app.** Ingestion, retrieval (with a measured evaluation), cited
> generation and a FastAPI + Next.js UI work end to end.
> The answer-level evaluation (LLM-only vs. RAG) is written and waiting for its first run.

```
question ─► acronym expansion ─► vector search, UU and PP pools separately ─► cross-encoder rerank
        ─► top 8 Pasal (+ UU 27/2026 Pasal 310 when a PP is cited) ─► Claude, one cited document per Pasal
        ─► answer with [n] citations to the exact Pasal text
```

## Corpus

| Regulation | Topic | Status |
|---|---|---|
| UU 27/2026 | Pelindungan Ketenagakerjaan | In force (revokes UU 13/2003) |
| PP 35/2021 | PKWT, outsourcing, working hours, termination (PHK) | In force where consistent with UU 27/2026 |
| PP 36/2021 | Wages (Pengupahan) | In force; scanned PDF, text from OCR |
| PP 51/2023 | First amendment to PP 36/2021 | In force (minimum-wage formula superseded by PP 49/2025) |
| PP 49/2025 | Second amendment to PP 36/2021 | In force |
| PP 37/2021 | Job-loss insurance (JKP) | In force (amended by PP 6/2025, not yet in the corpus) |

Sources and status come from [JDIH BPK](https://peraturan.bpk.go.id) and are listed in
[`data/sources.yaml`](data/sources.yaml).

## Ingestion pipeline

```
JDIH BPK PDF ──► text layer (PyMuPDF), or OCR (RapidOCR) for scans without one
             ──► strip page furniture ──► repair structural OCR errors
             ──► split by BAB / Bagian / Pasal ──► chunks.jsonl (one chunk per Pasal + metadata)
```

The PDFs are scans with a noisy OCR layer. The pipeline handles:

- **Page furniture**: "PRESIDEN REPUBLIK INDONESIA" headers (and OCR variants such as `PRESIDE}I` or
  `REPUBLIKINDONESIA`), page numbers, archive codes (`SK No 031793 A`), and catchwords that repeat the next page's
  first words.
- **Broken headings**: `PasaJ22`, `Pasd24l`, `Pasal T4`, `Pasa7224` are read as Pasal 22, 241, 74 and 224;
  inserted articles such as `Pasal 35I` keep their letter.
- **False headings**: a line like `Pasal 264,` inside a sentence is a reference, not a heading. A heading is
  accepted only if its number moves forward plausibly. BAB numbers are forced into sequence, so an OCR'd
  `XVII` that should be `XVIII` is corrected.
- **Ayat markers**: `(21` is read as `(2)`, and `ayat (1)` broken across lines is kept as a reference.
- **Amendments**: in PP 51/2023 and PP 49/2025 each new Pasal carries the instruction that introduced it
  ("Ketentuan ayat (1) Pasal 21 diubah …").
- **Elucidation**: Penjelasan chunks are kept apart from the body; "Cukup jelas." entries are dropped.
- **Scans without a text layer**: PP 36/2021 has none. [`scripts/ocr_pdf.py`](scripts/ocr_pdf.py) renders each
  page at 200 dpi, runs RapidOCR (ONNX, CPU, ~12 s per page), groups words into visual lines and saves them next to
  the PDF as `pp-36-2021.ocr.json`. The rest of the pipeline reads that file as if it were the text layer.

Result: **all Pasal headings recovered** (UU 27/2026: 313/313, PP 35/2021: 66/66, PP 36/2021: 86/86,
PP 37/2021: 50/50), 725 chunks.

Each chunk records its document, section (body or elucidation), BAB, Bagian, Pasal, pages, a readable context
path, and the document's status:

```json
{
  "chunk_id": "pp-35-2021:batang_tubuh:pasal-15",
  "context": "PP 35/2021 tentang … > BAB II PERJANJIAN KERJA WAKTU TERTENTU > Bagian Ketiga - Pemberian Uang Kompensasi > Pasal 15",
  "text": "(1) Pengusaha wajib memberikan uang kompensasi kepada Pekerja/Buruh …\n(2) …",
  "page_start": 11, "page_end": 11,
  "meta": {"status": "berlaku", "year": 2021, "type": "PP"}
}
```

## Retrieval

- **Embeddings**: `intfloat/multilingual-e5-small` (384-d), quantized ONNX through `fastembed`, no PyTorch.
  Chosen to run on an 8 GB laptop; it reads up to 512 tokens, enough for a whole Pasal.
- **Keyword search**: PostgreSQL full-text search with the Indonesian Snowball stemmer, which reduces
  "dipekerjakan", "pekerjaan" and "bekerja" to `kerja`.
- **Acronym expansion**: a small HR glossary (PKWT, PHK, JKP, UMP, THR, "kontrak", "gaji", "resign" …) appends the
  terms the regulations actually use. UU 27/2026 never writes "PKWT"; it spells out "Perjanjian Kerja waktu tertentu".
- **Reranking**: `BAAI/bge-reranker-v2-m3` (int8 ONNX) scores each question–Pasal pair, ~10 s per question on CPU.
- **Hierarchy-aware candidate pool**: the top 12 from the UU and the top 12 from the PPs are reranked together,
  so a long, similar-sounding PP cannot push the governing UU Pasal out of the candidates.
- **Pasal-level versioning**: an amending regulation restates every Pasal it changes in full, so a numbered
  Pasal in PP 51/2023 or PP 49/2025 is the new text of the same Pasal in PP 36/2021. The newest restatement wins;
  older versions are marked `superseded_by` (36 chunks) and left out of search. The rule uses Pasal numbers
  rather than the amendment instructions, which OCR often garbles
  ([`hrcopilot/ingest/versions.py`](hrcopilot/ingest/versions.py)).
- **Filters**: regulations in force only, Pasal not replaced by a later amendment, and only chunks that belong to
  a Pasal (preambles and general elucidations mention every topic and crowded out the specific Pasal).

### Evaluation

[`data/eval/questions.yaml`](data/eval/questions.yaml) holds 43 HR questions, each with the Pasal that answer it
and a reference answer: plain facts, HR vocabulary ("gaji", "resign", "kontrak"), **conflicts** between UU 27/2026
and an older PP, a **version** question (minimum-wage formula changed twice), and 3 questions the corpus cannot
answer. [`scripts/eval_retrieval.py`](scripts/eval_retrieval.py) scores each configuration on the 40 answerable
questions:

| Configuration | hit@1 | hit@5 | hit@8 | recall@5 | MRR@10 |
|---|---|---|---|---|---|
| vector | 57% | 80% | 85% | 74% | 0.67 |
| keyword (FTS) | 10% | 30% | 42% | 27% | 0.20 |
| hybrid (RRF) | 35% | 75% | 85% | 66% | 0.51 |
| vector + expansion | 57% | 85% | 92% | 79% | 0.70 |
| hybrid, tuned* | 48% | 85% | 92% | 79% | 0.62 |
| vector + expansion + rerank | 82% | 95% | 95% | 88% | 0.87 |
| hybrid, tuned* + rerank | 80% | 92% | 95% | 86% | 0.85 |
| **UU/PP pool + rerank** (used) | **82%** | **95%** | **100%** | **88%** | **0.88** |

\* keyword weight 0.3, `ts_rank_cd` length normalization, expansion on the keyword side only; tuned on this set.

Measured on the 5 regulations with a text layer, before PP 36/2021 was OCR'd. Re-run after adding PP 36/2021
(725 chunks), with the answer key left unchanged:

| Configuration | hit@1 | hit@5 | hit@8 | recall@5 | MRR@10 |
|---|---|---|---|---|---|
| vector | 50% | 78% | 82% | 72% | 0.62 |
| vector + expansion | 52% | 82% | 85% | 77% | 0.65 |
| **UU/PP pool + rerank** | **78%** | **95%** | **100%** | **90%** | **0.84** |

The drop in hit@1 comes from PP 36/2021 Pasal now ranking first on wage questions. Most are on topic but not in the
key, which was written before PP 36 was indexed. One was a real problem: for the minimum-wage formula, the
**original** PP 36/2021 Pasal 26, replaced twice since, ranked above the PP 49/2025 version, because the in-force
filter worked per regulation, not per Pasal. Pasal-level versioning (above) fixed it:
the PP 49/2025 version now ranks first.

| Configuration, 6 regulations + Pasal versioning | hit@1 | hit@5 | hit@8 | recall@5 | MRR@10 |
|---|---|---|---|---|---|
| vector + expansion | 55% | 85% | 88% | 79% | 0.67 |
| **UU/PP pool + rerank** (used) | **80%** | **95%** | **100%** | **90%** | **0.86** |

What the numbers say:

- **Reranking is the largest gain**: hit@1 goes from 57% to 82%.
- **Keyword search does not help here.** Fusing it in lowers hit@1 (57% → 35%) and even a tuned fusion only
  matches vector search with expansion. The regulations repeat the same terms in many Pasal, so term overlap
  says little about which Pasal answers the question.
- **Expansion matters for vocabulary questions**: without it the PKWT Pasal of UU 27/2026 is not found at all.
- **The UU/PP pool brings every answer into the 8 Pasal given to the model** (hit@8 100%). Conflict questions are
  the hardest (hit@5 75%): for "how long can a PKWT run?", PP 35/2021 Pasal 8 (5 years, outdated) still ranks above
  UU 27/2026 Pasal 82 (2 years). Retrieval alone cannot settle that; generation has to.

Caveats: 43 questions is a small set; the answer key was written by me, revised once after the first run (each
change is noted in the file) and is not yet checked by a second person; the tuned settings were chosen on the same
questions. A held-out set is planned.

## Generation

[`hrcopilot/generate.py`](hrcopilot/generate.py) sends the retrieved Pasal to Claude (`claude-opus-5-5`, effort
`medium`) as **one document per Pasal with citations enabled**. Each document carries a title
("UU 27/2026 Pasal 82") and context: the regulation's status, what it amends or is amended by, and the amendment
instruction. Claude's citations point to the exact text it relied on, and are rendered as `[n]` markers.

The system prompt (in Indonesian) makes the model:

- answer only from the documents, and say so when they do not contain the answer;
- prefer the UU over a PP that contradicts it (*lex superior*) and the newer amendment over the older text
  (*lex posterior*), and say which rule is outdated;
- treat OCR typos in the source text as typos, not as content.

When any PP is retrieved, **UU 27/2026 Pasal 310** is added to the context: it keeps older implementing
regulations in force only "sepanjang tidak bertentangan" with the new law, which is the legal ground for
preferring the UU. Refusals are handled, and the request opts into server-side fallbacks.

### Answer evaluation (LLM-only vs. RAG)

[`scripts/eval_answers.py`](scripts/eval_answers.py) asks every question twice: once to Claude with no
documents, once through HR Copilot. A judge model grades each answer against the reference answer, using
structured output: correct / partly correct / wrong, whether it states an outdated rule, whether it cites the right
Pasal, and whether it abstains on the unanswerable questions. Results go to `data/eval/results/`.

Not run yet. It sends about 170 billed requests. Known limitation: the judge is from the same model family as the
answerer.

## Running it

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows; on macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python scripts/download.py        # fetch the PDFs listed in data/sources.yaml
python scripts/ocr_pdf.py pp-36-2021   # OCR the scanned PP (~15 min on CPU)
python scripts/build_chunks.py    # write data/processed/chunks.jsonl
pytest                            # unit tests + a full-coverage check on PP 35/2021

docker compose up -d              # PostgreSQL 17 + pgvector on localhost:5433
python scripts/index.py           # embed and load all chunks (~1 min on CPU)
python scripts/search.py "berapa lama jangka waktu maksimal kontrak PKWT?" --mode hybrid -k 5
python scripts/eval_retrieval.py  # retrieval table above (~20 min, rerankers on CPU)
```

Answering needs Claude API credentials:

```bash
ant auth login                    # or set ANTHROPIC_API_KEY
python scripts/ask.py "Berapa lama maksimal kontrak PKWT?" --show-sources
streamlit run app/streamlit_app.py
python scripts/eval_answers.py --limit 3   # try a few first; the full run is ~170 requests
```

Without credentials, `ask.py` prints the retrieved Pasal, and the Streamlit app can show search results only
(turn off *Jawab dengan Claude*).

### Web app (FastAPI + Next.js)

```bash
uvicorn api.main:app --port 8000          # API: POST /api/ask, GET /api/meta, GET /api/health
cd web && npm install && npm run dev      # UI on http://localhost:3000
```

The API ([`api/main.py`](api/main.py)) returns the answer, Claude's citations and every retrieved Pasal in one JSON
response, and answers one question at a time (the reranker is CPU-heavy). Without credentials it still returns
the Pasal, with a notice. The UI ([`web/`](web/)) shows the answer with clickable `[n]` markers, the quoted
text behind each one, and the Pasal list, marking Pasal 310 when it was added for the hierarchy rule. The UI reads
the API address from `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`); the API allows the origins in
`HRCOPILOT_CORS_ORIGINS` (default `http://localhost:3000`).

## Roadmap

1. **Ingestion** ✅: download, clean, chunk per Pasal, OCR for scanned PDFs.
2. **Retrieval** ✅: pgvector, multilingual embeddings, acronym expansion, reranking, UU/PP candidate pools,
   Pasal-level versioning, 43-question evaluation set. Next: a held-out question set, a second reviewer for the
   answer key.
3. **Generation** ✅: cited answers, hierarchy rules, abstention. Next: first run of the LLM-only vs. RAG evaluation.
4. **Corpus**: add PP 6/2025 (JKP amendment) and implementing regulations of UU 27/2026 as they are issued.
5. **Text-to-SQL** over an HR star schema, and a router that combines regulations with company data.
6. **App**: FastAPI backend ✅, Next.js UI ✅, Streamlit demo ✅. Next: Docker for the whole stack, live demo.

## Disclaimer

A portfolio project, not legal advice. Check answers against the official regulation text.
