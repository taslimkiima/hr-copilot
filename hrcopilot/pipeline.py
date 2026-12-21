"""The retrieval pipeline used for answering: hierarchy-aware candidates, then a cross-encoder.

Why candidates are drawn per level of the regulatory hierarchy:
A question about "PKWT" matched many Pasal of PP 35/2021, which uses that acronym, and pushed
UU 27/2026 Pasal 82, the rule actually in force, to rank 21, out of the reranker's reach. Under
lex superior a UU prevails over a PP, and UU 27/2026 Pasal 310 keeps older PP in force only where
they do not contradict it. So the best-matching UU Pasal must always be considered: the pool takes
the top candidates from UU and from PP separately, and the reranker orders the union.
"""

from __future__ import annotations

from .rerank import rerank
from .retrieve import Hit, vector_search

LEVELS = (("UU",), ("PP",))


def candidates(conn, question: str, per_level: int = 12) -> list[Hit]:
    pool: dict[str, Hit] = {}
    for doc_types in LEVELS:
        for hit in vector_search(conn, question, k=per_level, expand=True, doc_types=doc_types):
            pool.setdefault(hit.chunk_id, hit)
    return list(pool.values())


def retrieve(conn, question: str, k: int = 8, per_level: int = 12, min_uu: int = 0) -> list[Hit]:
    """Top-k Pasal for a question. `min_uu` > 0 guarantees that many UU chunks in the result."""
    ranked = rerank(question, candidates(conn, question, per_level), k=10_000)
    return guarantee_uu(ranked, k, min_uu)


def _is_uu(hit: Hit) -> bool:
    return hit.doc_id.startswith("uu-")


def guarantee_uu(ranked: list[Hit], k: int, min_uu: int) -> list[Hit]:
    """First k of `ranked`, swapping the lowest non-UU hits for the best UU hits below k if fewer
    than `min_uu` UU hits made it. Order otherwise follows `ranked`."""
    top = ranked[:k]
    shortfall = min_uu - sum(map(_is_uu, top))
    extra = [h for h in ranked[k:] if _is_uu(h)][: max(0, shortfall)]
    if not extra:
        return top
    drop = {id(h) for h in [h for h in top if not _is_uu(h)][-len(extra):]}
    kept = [h for h in top if id(h) not in drop]
    return sorted(kept + extra, key=ranked.index)
