"""Embedding backends (OpenAI/Gemini API or deterministic local 384-d feature hashing)."""

import hashlib
import math
import re
import struct
from typing import Literal

from config import Config

from ..llm.client import BoundedLLMClient

EmbeddingMode = Literal["local", "llm"]

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def cosine_similarity(vec_a: list[float] | None, vec_b: list[float] | None) -> float:
    """Compute bounded cosine similarity [-1.0, 1.0] safely for zero-length or mismatched vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b):
        fa = float(a)
        fb = float(b)
        dot += fa * fb
        norm_a += fa * fa
        norm_b += fb * fb
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (math.sqrt(norm_a) * math.sqrt(norm_b))))


def local_hash_embedding(text: str, *, dim: int | None = None) -> list[float]:
    """Build a deterministic L2-normalized 384-d vector via signed word + char-trigram hashing.

    This runs 100% locally with zero network/API keys required, enabling offline retrieval
    tests and development demos while staying shape-compatible with pgvector VECTOR(384).
    """
    target_dim = max(32, int(dim or Config.VECTOR_EMBEDDING_DIM))
    tokens = _TOKEN_RE.findall((text or "").lower())
    if not tokens:
        return [0.0] * target_dim

    features: list[tuple[str, float]] = []
    for tok in tokens:
        features.append((f"w:{tok}", 2.0))
        padded = f"<{tok}>"
        if len(padded) >= 3:
            for i in range(len(padded) - 2):
                features.append((f"g:{padded[i:i+3]}", 1.0))

    for i in range(len(tokens) - 1):
        features.append((f"b:{tokens[i]}_{tokens[i+1]}", 1.5))

    vec = [0.0] * target_dim
    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        bucket_raw, sign_raw = struct.unpack("<II", digest)
        bucket = bucket_raw % target_dim
        sign = 1.0 if (sign_raw & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 0.0:
        return [0.0] * target_dim
    return [round(v / norm, 6) for v in vec]


class EmbedderService:
    """Selects deterministic local vectors or configured external LLM embedding APIs."""

    def __init__(self, llm_client: BoundedLLMClient | None = None):
        self.llm_client = llm_client or BoundedLLMClient()
        self.dim = int(Config.VECTOR_EMBEDDING_DIM)

    def embed_texts(
        self,
        texts: list[str],
        *,
        mode: EmbeddingMode = "local",
    ) -> tuple[list[list[float]], str]:
        if not texts:
            return [], "local-hash-384"

        if mode == "llm":
            vectors = self.llm_client.embed_texts(texts)
            for idx, vec in enumerate(vectors):
                if len(vec) != self.dim:
                    raise ValueError(
                        f"Embedding dimension mismatch at index {idx}: expected {self.dim}, got {len(vec)}."
                    )
            return vectors, f"{self.llm_client.provider}:{self.llm_client.embedding_model}"

        vectors = [local_hash_embedding(t, dim=self.dim) for t in texts]
        return vectors, f"local-hash-{self.dim}"
