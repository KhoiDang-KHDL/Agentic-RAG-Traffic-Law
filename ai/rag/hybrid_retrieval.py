from __future__ import annotations

import json
import logging
import sys
from functools import lru_cache

from qdrant_client import QdrantClient

from ai.infrastructure.config import settings
from ai.rag.bm25_index import BM25Index
from ai.rag.embedding_client import get_embedder
from ai.rag.reranker import cohere_rerank

logger = logging.getLogger(__name__)

QDRANT_URL = settings.qdrant_url
COLLECTION = settings.qdrant_collection
PARENT_DICT_PATH = settings.parent_dict_file

POOL_SIZE = 30
RERANK_POOL = 30
RRF_K = 60


def rrf_fuse(rankings: dict[str, list[str]], k: int = RRF_K) -> dict[str, float]:
    scores: dict[str, float] = {}
    for ranked_ids in rankings.values():
        for rank, cid in enumerate(ranked_ids, start=1):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
    return scores


class HybridRetriever:
    def __init__(self):
        self.qdrant = QdrantClient(url=QDRANT_URL, timeout=30)
        self.embedder = get_embedder()
        self.chunks = self._load_chunks_from_qdrant()
        self.by_id = {c["chunk_id"]: c for c in self.chunks}
        self.bm25 = BM25Index(self.chunks)
        self.parents: dict[str, dict] = json.loads(PARENT_DICT_PATH.read_text(encoding="utf-8"))
        logger.info("HybridRetriever sẵn sàng: %d chunk, %d parent", len(self.chunks), len(self.parents))

    def _load_chunks_from_qdrant(self) -> list[dict]:
        chunks, offset = [], None
        while True:
            points, offset = self.qdrant.scroll(COLLECTION, limit=1000, offset=offset,
                                                with_payload=True, with_vectors=False)
            chunks.extend(p.payload for p in points)
            if offset is None:
                return chunks

    def search_bm25(self, query: str, top_k: int = POOL_SIZE) -> list[str]:
        return [c["chunk_id"] for c, _ in self.bm25.search(query, top_k)]

    def search_vector(self, query: str, top_k: int = POOL_SIZE) -> list[str]:
        hits = self.qdrant.query_points(COLLECTION, query=self.embedder.embed_query(query),
                                        limit=top_k, with_payload=["chunk_id"]).points
        return [h.payload["chunk_id"] for h in hits]

    def rerank(self, query: str, chunk_ids: list[str], top_k: int) -> list[tuple[str, float]] | None:
        ranked = cohere_rerank(query, [self.by_id[c]["text"] for c in chunk_ids], top_k)
        if ranked is None:
            logger.warning("Không rerank được → dùng thứ tự RRF")
            return None
        return [(chunk_ids[i], score) for i, score in ranked]

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        bm25_ids = self.search_bm25(query)
        vector_ids = self.search_vector(query)
        fused = rrf_fuse({"bm25": bm25_ids, "vector": vector_ids})
        candidates = sorted(fused, key=fused.get, reverse=True)[:RERANK_POOL]

        reranked = self.rerank(query, candidates, top_k)
        if reranked is None:
            reranked = [(cid, None) for cid in candidates[:top_k]]

        results = []
        for cid, score in reranked:
            results.append({
                **self.by_id[cid],
                "score": score,
                "rrf": round(fused[cid], 4),
                "bm25_rank": bm25_ids.index(cid) + 1 if cid in bm25_ids else None,
                "vector_rank": vector_ids.index(cid) + 1 if cid in vector_ids else None,
            })
        return results

    def get_parent(self, parent_id: str) -> dict | None:
        return self.parents.get(parent_id)


@lru_cache(maxsize=1)
def get_retriever() -> HybridRetriever:
    return HybridRetriever()


def _print(results: list[dict]) -> None:
    for i, r in enumerate(results, 1):
        score = f"{r['score']:.3f}" if r["score"] is not None else "  -  "
        print(f"[{i}] rerank={score}  rrf={r['rrf']:.4f}  hạng BM25={r['bm25_rank']}  hạng vector={r['vector_rank']}")
        print(f"    {r['file_id']} · {r['article'][:70]}" + (f" · Khoản {r['clause_no']}" if r.get("clause_no") else ""))
        print(f"    {r['text'][:180].replace(chr(10), ' ')}...")


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    retriever = get_retriever()
    if len(sys.argv) > 1:
        _print(retriever.search(" ".join(sys.argv[1:])))
    else:
        while (q := input("\nCâu hỏi (q = thoát): ").strip()) not in ("q", "quit", "exit"):
            if q:
                _print(retriever.search(q))
