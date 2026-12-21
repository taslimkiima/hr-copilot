"""Dense embeddings with multilingual-e5-small, run through ONNX (fastembed), no PyTorch.

Why this model: it reads up to 512 tokens (a whole Pasal), was trained for
multilingual retrieval including Indonesian, and the quantized ONNX file is
~120 MB, so indexing runs on an 8 GB laptop. bge-m3 (1024-d, ~2.3 GB) is the
upgrade path when more memory is available.

e5 models expect "query: " / "passage: " prefixes. Vectors are L2-normalised,
so cosine distance in pgvector equals 1 - dot product.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from .config import EMBEDDING_MODEL, MODEL_CACHE

_CUSTOM_MODELS = {
    "intfloat/multilingual-e5-small": dict(hf="Xenova/multilingual-e5-small",
                                           model_file="onnx/model_quantized.onnx", dim=384),
}


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    if EMBEDDING_MODEL in _CUSTOM_MODELS:
        spec = _CUSTOM_MODELS[EMBEDDING_MODEL]
        supported = {m["model"] for m in TextEmbedding.list_supported_models()}
        if EMBEDDING_MODEL not in supported:
            TextEmbedding.add_custom_model(
                model=EMBEDDING_MODEL,
                pooling=PoolingType.MEAN,
                normalization=True,
                sources=ModelSource(hf=spec["hf"]),
                dim=spec["dim"],
                model_file=spec["model_file"],
            )
    return TextEmbedding(EMBEDDING_MODEL, threads=4, cache_dir=str(MODEL_CACHE))


def _embed(texts: list[str], batch_size: int) -> np.ndarray:
    return np.array(list(_model().embed(texts, batch_size=batch_size)), dtype=np.float32)


def embed_queries(texts: list[str], batch_size: int = 16) -> np.ndarray:
    return _embed([f"query: {t}" for t in texts], batch_size)


def embed_passages(texts: list[str], batch_size: int = 16) -> np.ndarray:
    return _embed([f"passage: {t}" for t in texts], batch_size)


def passage_text(chunk: dict) -> str:
    """What gets embedded: the location path gives the model context the Pasal text lacks."""
    parts = [chunk["context"]]
    if chunk.get("amendment_instruction"):
        parts.append(chunk["amendment_instruction"])
    parts.append(chunk["text"])
    return "\n".join(parts)
