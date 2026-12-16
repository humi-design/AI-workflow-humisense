"""Embedding provider boundary with a deterministic local fallback.

Configured OpenAI or Gemini embeddings go through the LLM gateway. When no
embedding provider is configured, or the provider fails, a local hashing
embedding keeps ingestion and retrieval deterministic and offline-safe.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.services.llm_gateway import LLMGateway

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_-]{1,}")


def tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall((text or "").lower())


def local_embedding(text: str, dimensions: int) -> list[float]:
    vector = [0.0] * dimensions
    words = tokens(text)
    for index, word in enumerate(words):
        digest = hashlib.blake2b(word.encode("utf-8"), digest_size=16).digest()
        position = int.from_bytes(digest[:8], "big") % dimensions
        sign = 1.0 if digest[8] % 2 == 0 else -1.0
        vector[position] += sign
        if index + 1 < len(words):
            bigram = f"{word} {words[index + 1]}"
            bigram_digest = hashlib.blake2b(bigram.encode("utf-8"), digest_size=16).digest()
            bigram_position = int.from_bytes(bigram_digest[:8], "big") % dimensions
            vector[bigram_position] += 0.5 if bigram_digest[8] % 2 == 0 else -0.5
    norm = math.sqrt(sum(value * value for value in vector))
    if norm:
        vector = [value / norm for value in vector]
    return vector


def cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=False))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        return 0.0
    return max(-1.0, min(1.0, dot / (left_norm * right_norm)))


class EmbeddingService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.gateway = LLMGateway(session, settings=settings)

    async def embed(
        self,
        *,
        organization_id: str,
        texts: list[str],
        user_id: str | None = None,
    ) -> tuple[list[list[float]], str]:
        if not texts:
            return [], "empty"
        if self.settings.memory_embedding_provider:
            try:
                vectors, model = await self.gateway.embed(
                    organization_id=organization_id,
                    texts=texts,
                    provider=self.settings.memory_embedding_provider,
                    model=self.settings.memory_embedding_model,
                    user_id=user_id,
                )
                if len(vectors) == len(texts):
                    return vectors, model
            except Exception as exc:  # noqa: BLE001 - local fallback is intentional
                logger.warning(
                    "memory_embedding_provider_fallback",
                    extra={
                        "event": "memory_embedding_provider_fallback",
                        "error": type(exc).__name__,
                    },
                )
        return (
            [local_embedding(text, self.settings.memory_embedding_dimensions) for text in texts],
            f"local-hash-v1:{self.settings.memory_embedding_dimensions}",
        )

    async def embed_query(self, *, organization_id: str, text: str) -> tuple[list[float], str]:
        vectors, model = await self.embed(organization_id=organization_id, texts=[text])
        return (vectors[0] if vectors else []), model


def embedding_payload(vector: list[float]) -> list[float]:
    return [round(float(value), 8) for value in vector]


def token_count(text: str) -> int:
    return len(tokens(text))


def memory_metadata(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}
