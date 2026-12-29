# HR Copilot

Question answering over Indonesian labor regulations, where every answer points back to the Pasal it came from.

**Live demo:** [hr-copilot-nine.vercel.app](https://hr-copilot-nine.vercel.app) (search results for 40 sample
questions; see [Running it locally](#running-it-locally) for the full app)

Indonesia replaced its main labor law in October 2026. UU 27/2026 on Pelindungan Ketenagakerjaan revokes
UU 13/2003 and the labor cluster of the Cipta Kerja law, but the older implementing regulations (PP 35/2021,
PP 36/2021 and others) stay in force "sepanjang tidak bertentangan" with it. For an HR team that means two
sources can give different answers to the same question. PP 35/2021 says a fixed-term contract (PKWT) can run
for five years; UU 27/2026 says two, extendable twice by a year each.

A general chatbot answers these questions from memory, usually from the old law, and rarely says which article it
relies on. I wanted something an HR team could check: answers built only from the regulation text, with the
Pasal and ayat cited, and with the newer and higher regulation taking precedence when the texts disagree.

```
question
  → expand HR shorthand (PKWT, PHK, "gaji", "resign" …) into the terms the regulations use
  → vector search in PostgreSQL/pgvector, UU and PP candidates kept in separate pools
  → cross-encoder reranking, top 8 Pasal
  → Claude answers from those Pasal only, citing the exact text it used
```

## What's in the corpus

| Regulation | Topic | Notes |
|---|---|---|
| UU 27/2026 | Pelindungan Ketenagakerjaan | Revokes UU 13/2003 |
| PP 35/2021 | PKWT, outsourcing, working hours, termination | Valid where it does not contradict UU 27/2026 |
| PP 36/2021 | Wages | Scanned PDF with no text layer, OCR'd |
| PP 51/2023 | First amendment to PP 36/2021 | |
| PP 49/2025 | Second amendment to PP 36/2021 | Current minimum-wage formula |
| PP 37/2021 | Job-loss insurance (JKP) | Amended by PP 6/2025, not added yet |

All documents come from [JDIH BPK](https://peraturan.bpk.go.id); the list with URLs and status is in
[`data/sources.yaml`](data/sources.yaml).

## Getting clean text out of the PDFs

Most of the work went here. The JDIH PDFs are scans, and their OCR layer is noisy enough to break any splitter
that trusts it: `PasaJ22`, `Pasd24l` and `Pasal T4` are Pasal 22, 241 and 74; `(21` is ayat (2); and every
page carries a "PRESIDEN REPUBLIK INDONESIA" header, a page number, an archive code and a catchword repeating the
first words of the next page.

The parser in [`hrcopilot/ingest/`](hrcopilot/ingest/) strips that page furniture, repairs the structural
tokens, and splits each regulation into one chunk per Pasal with its BAB, Bagian, page and a readable context path.
Two rules did most of the heavy lifting. A Pasal heading is accepted only if its number moves forward plausibly,
which filters out references like "Pasal 264," inside a sentence. BAB numbers are forced into sequence, so an
`XVII` that should be `XVIII` gets corrected.

PP 36/2021 had no text layer at all. [`scripts/ocr_pdf.py`](scripts/ocr_pdf.py) renders each page at 200 dpi and
runs RapidOCR on CPU (about 12 seconds a page). The rest of the pipeline reads that output as if it were the
PDF's own text.

Every Pasal heading is recovered: 313 of 313 in UU 27/2026, 66/66 in PP 35/2021, 86/86 in PP 36/2021 and 50/50
in PP 37/2021. That comes to 725 chunks in total. A test checks the PP 35/2021 count on every run.

### Amended articles

PP 36/2021 has been amended twice. An amending regulation restates each Pasal it changes in full, so Pasal 26 in
PP 49/2025 is simply the current text of Pasal 26 of PP 36/2021. [`versions.py`](hrcopilot/ingest/versions.py)
marks every older version as superseded and keeps it out of search (36 chunks). I match on Pasal numbers rather
than on the amendment instructions, because OCR garbles those too often to rely on.

## Retrieval, and how I measured it

I wrote 43 HR questions with the Pasal that answer each one and a reference answer
([`data/eval/questions.yaml`](data/eval/questions.yaml)). They cover plain facts, everyday HR vocabulary, conflicts
between UU 27/2026 and an older PP, a question whose answer changed across two amendments, and three questions the
corpus cannot answer. [`scripts/eval_retrieval.py`](scripts/eval_retrieval.py) scores a configuration on the 40
answerable ones.

Results on the five regulations that have a text layer:

| Configuration | hit@1 | hit@5 | hit@8 | MRR@10 |
|---|---|---|---|---|
| Vector search | 57% | 80% | 85% | 0.67 |
| Keyword search (Postgres FTS) | 10% | 30% | 42% | 0.20 |
| Hybrid, reciprocal rank fusion | 35% | 75% | 85% | 0.51 |
| Vector + query expansion | 57% | 85% | 92% | 0.70 |
| Vector + expansion + reranker | 82% | 95% | 95% | 0.87 |
| **UU/PP pools + reranker (used)** | **82%** | **95%** | **100%** | **0.88** |

With PP 36/2021 added and amended articles filtered out, the configuration in use scores **80% hit@1, 95% hit@5
and 100% hit@8** (MRR 0.86). In other words, the right Pasal is always among the eight the model gets to read.

A few things surprised me:

- Keyword search hurt. I expected hybrid search to win, as it often does. But the regulations repeat the same
  terms across dozens of articles, so word overlap says very little about which Pasal actually answers the
  question. Fusing it in dropped hit@1 from 57% to 35%.
- The reranker (`bge-reranker-v2-m3`) was the biggest single gain, from 57% to 82% at rank 1. It costs about ten
  seconds per question on a laptop CPU.
- Vocabulary mattered more than the model. UU 27/2026 never uses the word "PKWT"; it spells out "Perjanjian
  Kerja waktu tertentu". Without a small glossary, the article that governs contract length was not found at all.
- Retrieval cannot settle conflicts on its own. For "how long can a PKWT run?", the outdated PP 35/2021 Pasal 8 still
  ranks above UU 27/2026 Pasal 82, because it matches the question better. Splitting the candidates into a UU pool
  and a PP pool makes sure the UU article is always in the context, and the generation step decides between them.

The embedding model is `multilingual-e5-small`, run as quantized ONNX through `fastembed`. I picked it because the
whole stack has to run on a laptop with 8 GB of RAM; heavier models did not fit.

Limitations: 43 questions is a small set, I wrote the answer key myself and revised it once after the first run
(each change is noted in the file), and the hybrid settings were tuned on the same questions. A held-out set and a
second reviewer are next.

## Generating the answer

[`hrcopilot/generate.py`](hrcopilot/generate.py) sends each retrieved Pasal to Claude as its own document with
citations enabled, titled like "UU 27/2026 Pasal 82" and annotated with the regulation's status and amendment
history. The answer comes back with references to the exact sentences used, which the UI shows as clickable
`[n]` markers.

The instructions (in Indonesian) tell the model to answer only from those documents and to say so when they do not
contain the answer. When texts conflict, the law beats the regulation and the newer text beats the older one, and
the answer has to name the outdated rule. Whenever a PP is in the context, UU 27/2026 Pasal 310 is added too, since
that is the article that makes the old PPs give way.

[`scripts/eval_answers.py`](scripts/eval_answers.py) compares this against the same model answering with no
documents. A second model grades both answers against the reference: correct, partly correct or wrong; whether the
answer states an outdated rule; whether it cites the right Pasal; and whether it declines the unanswerable
questions. The script is ready but I have not run it yet; a full run is about 170 paid API calls.

## Running it locally

Requirements: Python 3.11, Docker, Node.js 20+.

```bash
python -m venv .venv
.venv\Scripts\activate                 # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python scripts/download.py             # regulation PDFs from JDIH BPK
python scripts/ocr_pdf.py pp-36-2021   # about 15 minutes on CPU
python scripts/build_chunks.py
pytest

docker compose up -d                   # PostgreSQL 17 + pgvector on port 5433
python scripts/index.py                # embeds and loads the 725 chunks, about a minute
python scripts/eval_retrieval.py       # the table above, about 20 minutes
```

The web app is a FastAPI backend and a Next.js front end:

```bash
uvicorn api.main:app --port 8000
cd web && npm install && npm run dev   # http://localhost:3000
```

The online demo is the same front end in a static mode. The backend needs a database and about a gigabyte of
models, which free hosting does not offer, so [`scripts/build_demo.py`](scripts/build_demo.py) runs the 40
answerable evaluation questions through the real pipeline and saves the results in `web/public/demo/`. A build on
Vercel switches to that mode automatically; set `NEXT_PUBLIC_API_URL` there to point it at a live API instead.

Generated answers need a Claude API key. Copy `.env.example` to `.env` and fill in `ANTHROPIC_API_KEY` (or sign in
with `ant auth login`). Without a key, the app and `scripts/ask.py` still work as a search tool and show the
relevant Pasal. A smaller Streamlit demo is in [`app/`](app/).

## Project layout

```
hrcopilot/ingest/   PDF text and OCR cleanup, Pasal chunker, amendment versioning
hrcopilot/          embeddings, search, reranking, answer generation
api/                FastAPI service
web/                Next.js front end
scripts/            download, OCR, indexing, evaluation, command-line Q&A
data/eval/          question set and saved results
tests/              41 tests: parser fixes, chunking, retrieval logic, generation, API
```

## What's next

- Run the answer evaluation and publish the LLM-only vs. RAG numbers.
- Add PP 6/2025 and the implementing regulations of UU 27/2026 as they come out.
- Text-to-SQL over an HR data warehouse, so a question can combine the regulation with company data (for
  example, which employees on PKWT are past the two-year limit).
- Docker for the whole stack and a public demo.

This is a portfolio project, not legal advice. Always check an answer against the official regulation text.
