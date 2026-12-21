"""Measure retrieval on data/eval/questions.yaml.

For every answerable question (non-empty `relevant`) and every configuration:
  Hit@1, Hit@5   share of questions with a relevant Pasal at rank 1 / in the top 5
  Hit@8          ... in the top 8, the context the answer generator will receive
  Recall@5       share of a question's relevant Pasal found in the top 5, averaged
  MRR@10         mean of 1 / rank of the first relevant Pasal (0 if not in the top 10)

A hit counts when a retrieved chunk is in the body (batang tubuh) of the right regulation and Pasal.
Several chunks of one long Pasal count once, at the rank of the first.

    python scripts/eval_retrieval.py            # all configurations
    python scripts/eval_retrieval.py --show-misses
"""

import argparse
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hrcopilot.pipeline import retrieve  # noqa: E402
from hrcopilot.rerank import rerank  # noqa: E402
from hrcopilot.retrieve import connect, hybrid_search, keyword_search, vector_search  # noqa: E402

# Hybrid settings found by an ablation on this same set (length-normalised ts_rank, keyword weight 0.3);
# treat their scores as optimistic until a held-out set confirms them.
TUNED_HYBRID = dict(expand=True, norm=2, weights={"vector": 1.0, "keyword": 0.3})

CONFIGS = {
    "vector": lambda c, q: vector_search(c, q, k=20, expand=False),
    "keyword": lambda c, q: keyword_search(c, q, k=20, expand=False),
    "hybrid (RRF)": lambda c, q: hybrid_search(c, q, k=20, expand=False),
    "vector + expansion": lambda c, q: vector_search(c, q, k=20, expand=True),
    "hybrid tuned*": lambda c, q: hybrid_search(c, q, k=20, **TUNED_HYBRID),
    "vector + expansion + rerank": lambda c, q: rerank(q, vector_search(c, q, k=20, expand=True), k=20),
    "hybrid tuned* + rerank": lambda c, q: rerank(q, hybrid_search(c, q, k=20, **TUNED_HYBRID), k=20),
    "UU/PP pool + rerank": lambda c, q: retrieve(c, q, k=20),
}
K_DEPTH = 10


def ranked_pasal(hits) -> list[str]:
    """'doc#pasal' for body chunks, in rank order, duplicates removed."""
    out: list[str] = []
    for h in hits:
        key = f"{h.doc_id}#{h.pasal}" if h.section == "batang_tubuh" else f"{h.doc_id}#penjelasan-{h.pasal}"
        if key not in out:
            out.append(key)
    return out


def score(ranking: list[str], relevant: list[str]) -> dict:
    first = next((i for i, key in enumerate(ranking[:K_DEPTH], 1) if key in relevant), None)
    return {
        "hit@1": float(bool(ranking) and ranking[0] in relevant),
        "hit@5": float(any(key in relevant for key in ranking[:5])),
        "hit@8": float(any(key in relevant for key in ranking[:8])),
        "recall@5": sum(r in ranking[:5] for r in relevant) / len(relevant),
        "mrr@10": 1 / first if first else 0.0,
        "first_rank": first,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show-misses", action="store_true", help="list questions the last configuration missed")
    ap.add_argument("--only", nargs="*", help="run only these configurations")
    args = ap.parse_args()

    items = yaml.safe_load((ROOT / "data/eval/questions.yaml").read_text(encoding="utf-8"))["items"]
    answerable = [it for it in items if it["relevant"]]
    results: dict[str, list[dict]] = {}

    with connect() as conn:
        for name, search in CONFIGS.items():
            if args.only and name not in args.only:
                continue
            print(f"running {name} ...", flush=True)
            rows = []
            for it in answerable:
                ranking = ranked_pasal(search(conn, it["question"]))
                rows.append({"id": it["id"], "category": it["category"], "top5": ranking[:5],
                             **score(ranking, it["relevant"])})
            results[name] = rows

    metrics = ["hit@1", "hit@5", "hit@8", "recall@5", "mrr@10"]
    print(f"\nRetrieval on {len(answerable)} answerable questions\n")
    print("| Configuration | " + " | ".join(m.replace("@", "@") for m in metrics) + " |")
    print("|---|" + "---|" * len(metrics))
    summary = {}
    for name, rows in results.items():
        means = {m: sum(r[m] for r in rows) / len(rows) for m in metrics}
        summary[name] = means
        cells = [f"{means[m]:.2f}" if m == "mrr@10" else f"{means[m]:.0%}" for m in metrics]
        print(f"| {name} | " + " | ".join(cells) + " |")

    best = list(results)[-1]
    by_cat = defaultdict(list)
    for r in results[best]:
        by_cat[r["category"]].append(r["hit@5"])
    print(f"\nHit@5 by category ({best}):")
    for cat, vals in sorted(by_cat.items()):
        print(f"  {cat:16} {sum(vals) / len(vals):.0%}  (n={len(vals)})")

    if args.show_misses:
        rel = {it["id"]: it for it in answerable}
        print(f"\nNot in top 5 ({best}):")
        for r in results[best]:
            if not r["hit@5"]:
                it = rel[r["id"]]
                print(f"  {r['id']} [{it['category']}] {it['question']}")
                print(f"       expected {it['relevant']}, rank {r['first_rank'] or '>10'}; got {r['top5']}")

    suffix = "-partial" if args.only else ""
    out = ROOT / "data/eval/results" / f"retrieval-{date.today()}{suffix}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "per_question": results}, indent=1, ensure_ascii=False),
                   encoding="utf-8")
    print(f"\nSaved {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
