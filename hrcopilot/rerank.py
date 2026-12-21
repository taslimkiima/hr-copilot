"""Second-stage reranking with a multilingual cross-encoder (bge-reranker-v2-m3, INT8 ONNX).

A bi-encoder (the embedding model) scores question and passage separately; a cross-encoder reads
them together, so it judges whether a Pasal actually answers the question. It is too slow for the
whole corpus, so it only reorders the first-stage candidates.
"""

from __future__ import annotations

from functools import lru_cache

from .config import MODEL_CACHE, RERANKER_MODEL
from .retrieve import Hit

MAX_PASSAGE_CHARS = 1500  # keeps CPU latency reasonable; the key clauses of a Pasal come first


@lru_cache(maxsize=1)
def _model():
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    return TextCrossEncoder(RERANKER_MODEL, threads=4, cache_dir=str(MODEL_CACHE))


def rerank(question: str, hits: list[Hit], k: int = 10) -> list[Hit]:
    if not hits:
        return []
    passages = [f"{h.context}\n{h.text}"[:MAX_PASSAGE_CHARS] for h in hits]
    scores = list(_model().rerank(question, passages, batch_size=4))
    for hit, s in zip(hits, scores):
        hit.ranks["rerank_input"] = next(iter(hit.ranks.values()), None)
        hit.score = float(s)
    return sorted(hits, key=lambda h: h.score, reverse=True)[:k]
