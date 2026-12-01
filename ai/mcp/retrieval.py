from __future__ import annotations

import argparse
import logging

from mcp.server.mcpserver import MCPServer
from tavily import AsyncTavilyClient

from ai.infrastructure.config import settings

logger = logging.getLogger(__name__)

SEARCH_DEPTH = settings.tavily_search_depth
MAX_RESULTS = settings.tavily_max_results
INCLUDE_DOMAINS = settings.include_domains
MAX_CHARS = settings.web_content_max_chars

server = MCPServer(
    "retrieval",
    instructions="Tìm văn bản/bài viết pháp luật giao thông trên các trang web tin cậy của Việt Nam.",
)


@server.tool()
async def web_search(query: str, max_results: int = MAX_RESULTS) -> dict:
    key = settings.secret(settings.tavily_api_key)
    if not key:
        return {"results": [], "error": "missing_TAVILY_API_KEY", "credits": 0}
    try:
        resp = await AsyncTavilyClient(api_key=key).search(
            query,
            search_depth=SEARCH_DEPTH,
            max_results=max(1, min(max_results, 10)),
            include_domains=INCLUDE_DOMAINS,
            include_usage=True,
        )
    except Exception as e:
        logger.warning("Tavily lỗi: %s: %s", type(e).__name__, str(e)[:150])
        return {"results": [], "error": f"tavily_{type(e).__name__}", "credits": 0}

    results = [{
        "title": r.get("title", ""),
        "url": r.get("url", ""),
        "content": (r.get("content") or "")[:MAX_CHARS],
        "tavily_score": r.get("score"),
    } for r in resp.get("results", []) if r.get("content")]
    return {"results": results, "error": None, "credits": (resp.get("usage") or {}).get("credits")}


def main(default_port: int = 8100) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=default_port)
    args = ap.parse_args()
    print(f"MCP retrieval server: http://{args.host}:{args.port}/mcp  (domains: {', '.join(INCLUDE_DOMAINS)})")
    server.run(transport="streamable-http", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
