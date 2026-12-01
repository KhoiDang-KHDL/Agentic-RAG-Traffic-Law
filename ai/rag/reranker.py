from __future__ import annotations

import logging
from functools import lru_cache

import cohere

from ai.infrastructure.config import settings

logger = logging.getLogger(__name__)

RERANK_MODEL = settings.rerank_model


@lru_cache(maxsize=1)
def _client() -> cohere.ClientV2 | None:
    key = settings.secret(settings.cohere_api_key)
    if not key:
        logger.warning("Không có COHERE_API_KEY → không rerank được")
        return None
    return cohere.ClientV2(api_key=key)


def cohere_rerank(query: str, documents: list[str], top_n: int) -> list[tuple[int, float]] | None:
    client = _client()
    if client is None or not documents:
        return None
    try:
        resp = client.rerank(model=RERANK_MODEL, query=query, documents=documents,
                             top_n=min(top_n, len(documents)))
    except Exception as e:
        logger.warning("Rerank lỗi (%s: %s)", type(e).__name__, str(e)[:120])
        return None
    return [(r.index, float(r.relevance_score)) for r in resp.results]
