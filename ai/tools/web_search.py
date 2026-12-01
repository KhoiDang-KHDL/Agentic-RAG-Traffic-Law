from __future__ import annotations

import logging
from typing import Any

from ai.mcp.client import RERANK_URL, RETRIEVAL_URL, MCPToolError, call_tool

logger = logging.getLogger(__name__)


async def web_search(query: str, top_k: int = 3, *,
                     retrieval_server: Any = RETRIEVAL_URL, rerank_server: Any = RERANK_URL) -> list[dict]:
    try:
        found = await call_tool(retrieval_server, "web_search", {"query": query, "max_results": top_k})
    except MCPToolError as e:
        logger.warning("Bỏ qua web search: %s", e)
        return []
    if found.get("error"):
        logger.warning("Bỏ qua web search: %s", found["error"])
        return []

    docs = [{"text": r["content"], "title": r["title"], "url": r["url"],
             "tavily_score": r.get("tavily_score"), "score": None, "origin": "web"}
            for r in found.get("results", [])]
    if len(docs) < 2:
        return docs

    try:
        ranked = await call_tool(rerank_server, "rerank_documents",
                                 {"query": query, "documents": [d["text"] for d in docs], "top_n": top_k})
    except MCPToolError as e:
        logger.warning("Không rerank được kết quả web (%s) → giữ thứ tự Tavily", e)
        return docs[:top_k]
    if ranked.get("error") or not ranked.get("results"):
        return docs[:top_k]
    return [{**docs[r["index"]], "score": r["score"]} for r in ranked["results"]]
