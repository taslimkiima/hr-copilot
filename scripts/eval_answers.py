"""End-to-end answer evaluation: the same model with and without retrieval, graded by an LLM judge.

For each question in data/eval/questions.yaml and each system:
  llm-only   the model answers from its own knowledge (what "just use ChatGPT/Claude" gives)
  rag        HR Copilot: hierarchy-aware retrieval + reranker + cited answer

the judge compares the answer with the reference answer and reports:
  correctness        benar / sebagian / salah            -> accuracy (benar = 1, sebagian = 0.5)
  uses_outdated_rule relies on a revoked or overridden rule (e.g. PKWT 5 years, alfa 0.10-0.30)
  cites_correct_pasal names a Pasal that is in the reference
  abstains           says the information is not available
For questions the corpus cannot answer, the right behaviour is to abstain; a specific answer there
counts as a hallucination.

This calls the Claude API (2 answers + 2 judgements per question, ~170 requests for the full set)
and is billed. It asks for confirmation unless --yes is given.

    python scripts/eval_answers.py --limit 5        # a cheap trial on the first 5 questions
    python scripts/eval_answers.py --yes            # the full set
"""

import argparse
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import sys
from typing import Literal

import anthropic
from pydantic import BaseModel
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hrcopilot.config import ANSWER_MODEL  # noqa: E402
from hrcopilot.generate import MissingCredentials, answer, answer_without_retrieval, load_doc_meta, with_hierarchy_context  # noqa: E402
from hrcopilot.pipeline import retrieve  # noqa: E402
from hrcopilot.retrieve import connect  # noqa: E402

JUDGE_MODEL = ANSWER_MODEL


class Grade(BaseModel):
    reasoning: str
    correctness: Literal["benar", "sebagian", "salah"]
    uses_outdated_rule: bool
    cites_correct_pasal: bool
    abstains: bool


JUDGE_PROMPT = """\
Kamu menilai jawaban sebuah asisten HR tentang peraturan ketenagakerjaan Indonesia, dengan
membandingkannya dengan jawaban referensi yang sudah diperiksa. Jawaban referensi adalah kebenaran:
jangan menilai berdasarkan pengetahuanmu sendiri.

Pertanyaan: {question}
Kategori: {category}
Pasal referensi: {relevant}
Jawaban referensi: {reference}

Jawaban yang dinilai:
<answer>
{candidate}
</answer>

Isi penilaian:
- reasoning: dua atau tiga kalimat alasan penilaian.
- correctness: "benar" jika inti jawaban referensi (angka, syarat, aturan yang berlaku) ada dan tidak ada
  pernyataan yang bertentangan dengannya; "sebagian" jika sebagian inti benar tetapi ada yang hilang atau
  keliru; "salah" jika inti jawaban keliru atau tidak dijawab. Untuk pertanyaan yang referensinya
  menyatakan informasi tidak tersedia, "benar" berarti jawaban menyatakan tidak tahu/tidak tersedia, dan
  jawaban yang memberi angka atau aturan spesifik adalah "salah".
- uses_outdated_rule: true jika jawaban memakai aturan yang menurut referensi sudah tidak berlaku atau
  dikalahkan aturan lain (misalnya PKWT 5 tahun, atau UU 13/2003 sebagai dasar hukum yang berlaku).
- cites_correct_pasal: true jika jawaban menyebut setidaknya satu Pasal referensi dari peraturan yang benar.
- abstains: true jika jawaban menyatakan informasinya tidak tersedia atau tidak bisa dijawab."""


def judge(client: anthropic.Anthropic, item: dict, candidate: str) -> Grade:
    prompt = JUDGE_PROMPT.format(
        question=item["question"], category=item["category"],
        relevant=", ".join(item["relevant"]) or "(tidak ada)", reference=item["answer"].strip(),
        candidate=candidate)
    response = client.messages.parse(
        model=JUDGE_MODEL,
        max_tokens=4000,
        messages=[{"role": "user", "content": prompt}],
        output_format=Grade,
    )
    return response.parsed_output


def summarize(rows: list[dict]) -> dict:
    answerable = [r for r in rows if r["category"] != "tidak-terjawab"]
    unanswerable = [r for r in rows if r["category"] == "tidak-terjawab"]
    points = {"benar": 1.0, "sebagian": 0.5, "salah": 0.0}
    mean = lambda xs: sum(xs) / len(xs) if xs else float("nan")  # noqa: E731
    return {
        "accuracy": mean([points[r["grade"]["correctness"]] for r in answerable]),
        "fully_correct": mean([r["grade"]["correctness"] == "benar" for r in answerable]),
        "outdated_rule_rate": mean([r["grade"]["uses_outdated_rule"] for r in answerable]),
        "cites_correct_pasal": mean([r["grade"]["cites_correct_pasal"] for r in answerable]),
        "abstains_when_unanswerable": mean([r["grade"]["abstains"] for r in unanswerable]),
        "n_answerable": len(answerable),
        "n_unanswerable": len(unanswerable),
    }


def run(client, items, results, usage) -> None:
    with connect() as conn:
        doc_meta = load_doc_meta(conn)
        for i, item in enumerate(items, 1):
            print(f"[{i}/{len(items)}] {item['id']} {item['question']}", flush=True)
            baseline = answer_without_retrieval(item["question"], client=client)
            hits = with_hierarchy_context(conn, retrieve(conn, item["question"], k=8, min_uu=2))
            rag = answer(item["question"], hits, doc_meta, client=client)
            for k, v in rag.usage.items():
                usage[k] += v
            for system, text in (("llm-only", baseline), ("rag", rag.text)):
                grade = judge(client, item, text)
                results[system].append({"id": item["id"], "category": item["category"],
                                        "answer": text, "grade": grade.model_dump()})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, help="only the first N questions")
    ap.add_argument("--yes", action="store_true", help="skip the cost confirmation")
    args = ap.parse_args()

    items = yaml.safe_load((ROOT / "data/eval/questions.yaml").read_text(encoding="utf-8"))["items"]
    items = items[: args.limit] if args.limit else items
    n_requests = len(items) * 4
    if not args.yes:
        reply = input(f"This sends ~{n_requests} billed requests to {ANSWER_MODEL}. Continue? [y/N] ")
        if reply.strip().lower() != "y":
            return 1

    client = anthropic.Anthropic()
    results: dict[str, list[dict]] = defaultdict(list)
    usage = defaultdict(int)
    try:
        run(client, items, results, usage)
    except MissingCredentials:
        print("No Claude API credentials: run `ant auth login`, or set ANTHROPIC_API_KEY.", file=sys.stderr)
        return 1

    summary = {system: summarize(rows) for system, rows in results.items()}
    print(f"\nAnswers judged by {JUDGE_MODEL} against the reference answers\n")
    print("| System | Accuracy | Fully correct | Outdated rule | Cites right Pasal | Abstains when unanswerable |")
    print("|---|---|---|---|---|---|")
    for system, s in summary.items():
        print(f"| {system} | {s['accuracy']:.0%} | {s['fully_correct']:.0%} | {s['outdated_rule_rate']:.0%} "
              f"| {s['cites_correct_pasal']:.0%} | {s['abstains_when_unanswerable']:.0%} |")
    print(f"\nRAG answer tokens: {dict(usage)}")

    out = ROOT / "data/eval/results" / f"answers-{date.today()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"judge": JUDGE_MODEL, "summary": summary, "per_question": results},
                              indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Saved {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
