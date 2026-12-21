"""Try retrieval from the command line.

    python scripts/search.py "berapa lama PKWT boleh diperpanjang?"
    python scripts/search.py "uang pesangon" --mode keyword -k 5
"""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hrcopilot.retrieve import SEARCHERS, connect  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--mode", choices=SEARCHERS, default="hybrid")
    ap.add_argument("-k", type=int, default=5)
    ap.add_argument("--include-revoked", action="store_true", help="also search regulations no longer in force")
    args = ap.parse_args()

    with connect() as conn:
        hits = SEARCHERS[args.mode](conn, args.question, k=args.k, in_force_only=not args.include_revoked)
    for i, h in enumerate(hits, 1):
        ranks = ", ".join(f"{s} #{r}" for s, r in h.ranks.items())
        print(f"\n[{i}] {h.citation}  (score {h.score:.4f}; {ranks}; hlm. {h.page_start})")
        print(f"    {h.context}")
        snippet = h.text.replace("\n", " ")
        print(f"    {snippet[:400]}{'…' if len(snippet) > 400 else ''}")


if __name__ == "__main__":
    main()
