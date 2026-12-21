"""Ask HR Copilot a question from the command line.

    python scripts/ask.py "Berapa lama maksimal kontrak PKWT?"
    python scripts/ask.py "..." --show-sources

Needs Claude API credentials: run `ant auth login`, or set ANTHROPIC_API_KEY.
"""

import argparse
from pathlib import Path
import sys

import anthropic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hrcopilot.generate import MissingCredentials, answer, load_doc_meta, with_hierarchy_context  # noqa: E402
from hrcopilot.pipeline import retrieve  # noqa: E402
from hrcopilot.retrieve import connect  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("-k", type=int, default=8, help="number of Pasal given to the model")
    ap.add_argument("--show-sources", action="store_true", help="list every retrieved Pasal")
    args = ap.parse_args()

    with connect() as conn:
        hits = with_hierarchy_context(conn, retrieve(conn, args.question, k=args.k, min_uu=2))
        doc_meta = load_doc_meta(conn)

    try:
        result = answer(args.question, hits, doc_meta)
    except MissingCredentials:
        print("Belum ada kredensial Claude API: jalankan `ant auth login`, atau set ANTHROPIC_API_KEY.\n"
              "Sementara itu, ini Pasal yang ditemukan retrieval:", file=sys.stderr)
        for h in hits:
            print(f"  - {h.citation} (hlm. {h.page_start})")
        return 1
    except anthropic.AuthenticationError:
        print("Kredensial Claude API tidak valid atau belum ada. Jalankan `ant auth login`, "
              "atau set ANTHROPIC_API_KEY.", file=sys.stderr)
        return 1
    except anthropic.APIConnectionError:
        print("Tidak bisa terhubung ke Claude API. Periksa koneksi internet.", file=sys.stderr)
        return 1
    except anthropic.RateLimitError:
        print("Batas pemakaian Claude API tercapai. Coba lagi nanti.", file=sys.stderr)
        return 1
    except anthropic.APIStatusError as e:
        print(f"Claude API error {e.status_code}: {e.message}", file=sys.stderr)
        return 1

    print(result.text)
    if result.citations:
        print("\nKutipan:")
        for c in result.citations:
            snippet = " ".join(c.cited_text.split())
            print(f"  [{c.number}] {c.title}: \"{snippet[:220]}{'…' if len(snippet) > 220 else ''}\"")
    if args.show_sources:
        print("\nPasal yang diberikan ke model:")
        for h in result.sources:
            print(f"  - {h.citation} (hlm. {h.page_start})")
    if result.usage:
        print(f"\n[{result.model}; {result.usage['input_tokens']} input / "
              f"{result.usage['output_tokens']} output tokens]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
