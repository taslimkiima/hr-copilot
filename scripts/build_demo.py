"""Precompute search results for the static demo of the web UI (e.g. on Vercel, with no backend).

Needs the API running (uvicorn api.main:app --port 8000). Writes web/public/demo/:
questions.json (the list, grouped by topic) and one <id>.json per question, in the same shape as POST /api/ask.

    python scripts/build_demo.py
    python scripts/build_demo.py --llm      # include generated answers (needs Claude credentials; billed)
"""

import argparse
import json
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "public" / "demo"

# Question id ranges in data/eval/questions.yaml, by topic.
TOPICS = [
    ("Kontrak kerja (PKWT) dan outsourcing", 1, 8),
    ("Jam kerja, lembur, dan cuti", 9, 19),
    ("Upah", 20, 26),
    ("Jaminan kehilangan pekerjaan (JKP)", 27, 31),
    ("PHK dan pesangon", 32, 38),
    ("Status peraturan", 39, 40),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--llm", action="store_true", help="also store Claude's answers")
    args = ap.parse_args()

    items = yaml.safe_load((ROOT / "data/eval/questions.yaml").read_text(encoding="utf-8"))["items"]
    by_num = {int(it["id"][1:]): it for it in items}
    meta = requests.get(f"{args.api}/api/meta", timeout=30).json()

    OUT.mkdir(parents=True, exist_ok=True)
    groups = []
    for title, first, last in TOPICS:
        questions = []
        for n in range(first, last + 1):
            it = by_num[n]
            print(f"{it['id']} {it['question']}", flush=True)
            r = requests.post(f"{args.api}/api/ask", timeout=600,
                              json={"question": it["question"], "k": 8, "use_llm": args.llm})
            r.raise_for_status()
            result = r.json()
            if not args.llm:
                result["notice"] = None
            (OUT / f"{it['id']}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
            questions.append({"id": it["id"], "question": it["question"]})
        groups.append({"topic": title, "questions": questions})

    (OUT / "questions.json").write_text(
        json.dumps({"corpus": meta["corpus"], "with_answers": args.llm, "groups": groups},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Wrote {sum(len(g['questions']) for g in groups)} questions to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
