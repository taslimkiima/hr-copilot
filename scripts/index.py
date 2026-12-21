"""Load documents and chunks into PostgreSQL, embedding each chunk with multilingual-e5-small.

Re-running replaces everything, so the index always matches chunks.jsonl.
"""

import json
from pathlib import Path
import sys
import time

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hrcopilot.embed import embed_passages, passage_text  # noqa: E402
from hrcopilot.retrieve import connect  # noqa: E402

CHUNKS = ROOT / "data" / "processed" / "chunks.jsonl"


def main() -> None:
    docs = yaml.safe_load((ROOT / "data" / "sources.yaml").read_text(encoding="utf-8"))["documents"]
    chunks = [json.loads(line) for line in CHUNKS.open(encoding="utf-8")]
    indexed_docs = {c["doc_id"] for c in chunks}

    print(f"Embedding {len(chunks)} chunks with multilingual-e5-small (ONNX, CPU) ...")
    t0 = time.time()
    vectors = embed_passages([passage_text(c) for c in chunks])
    print(f"Embedded in {time.time() - t0:.0f}s")

    with connect() as conn:
        # Databases created before Pasal-level versioning lack this column.
        conn.execute("ALTER TABLE chunks ADD COLUMN IF NOT EXISTS superseded_by TEXT REFERENCES documents(id)")
        conn.execute("TRUNCATE documents CASCADE")
        for d in docs:
            if d["id"] not in indexed_docs:
                continue
            conn.execute(
                """INSERT INTO documents (id, type, number, year, title, status, amends, amended_by, detail_url)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                [d["id"], d["type"], d["number"], d["year"], d["title"], d["status"],
                 d.get("amends", []), d.get("amended_by", []), d.get("detail_url")],
            )
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO chunks (chunk_id, doc_id, section, pasal, bab, bab_title, bagian, page_start,
                                       page_end, context, text, amendment_instruction, superseded_by, embedding)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                [[c["chunk_id"], c["doc_id"], c["section"], c["pasal"], c["bab"], c["bab_title"], c["bagian"],
                  c["page_start"], c["page_end"], c["context"], c["text"], c["amendment_instruction"],
                  c.get("superseded_by"), v]
                 for c, v in zip(chunks, vectors)],
            )
        n = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
    print(f"Indexed {n} chunks from {len(indexed_docs)} documents.")


if __name__ == "__main__":
    main()
