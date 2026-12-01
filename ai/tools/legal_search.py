from __future__ import annotations

import asyncio
import logging
import sys

from ai.infrastructure.config import settings
from ai.rag.hybrid_retrieval import get_retriever
from ai.tools.web_search import web_search

logger = logging.getLogger(__name__)

SCORE_THRESHOLD = settings.score_threshold
TOP_K = settings.knowledge_top_k


async def search_law(query: str, top_k: int = TOP_K, allow_web: bool = True, **web_kwargs) -> dict:
    retriever = get_retriever()
    local = await asyncio.to_thread(retriever.search, query, top_k)
    for d in local:
        d["origin"] = "local"
    top_score = local[0]["score"] if local else None

    if not local:
        reason = "no_local_result"
    elif top_score is None:
        reason = "no_rerank_score"
    elif top_score < SCORE_THRESHOLD:
        reason = "low_score"
    else:
        reason = "local_ok"

    need_web = reason in ("no_local_result", "low_score")
    if need_web and not allow_web:
        reason = "web_disabled"
    web = await web_search(query, **web_kwargs) if need_web and allow_web else []
    return {"local": local, "web": web, "top_score": top_score, "used_web": bool(web), "reason": reason}


def _print(res: dict) -> None:
    score = f"{res['top_score']:.3f}" if res["top_score"] is not None else "-"
    print(f"Điểm kho cao nhất: {score} (ngưỡng {SCORE_THRESHOLD}) → {res['reason']} | dùng web: {res['used_web']}")
    for d in res["local"][:3]:
        s = f"{d['score']:.3f}" if d["score"] is not None else "  -  "
        print(f"  [kho] {s}  {d['file_id']} · {d['article'][:70]}")
    for d in res["web"]:
        s = f"{d['score']:.3f}" if d["score"] is not None else "  -  "
        print(f"  [web] {s}  {d['title'][:70]}\n              {d['url']}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    _print(asyncio.run(search_law(" ".join(sys.argv[1:]) or "Phí đăng kiểm xe ô tô năm 2026 là bao nhiêu")))
