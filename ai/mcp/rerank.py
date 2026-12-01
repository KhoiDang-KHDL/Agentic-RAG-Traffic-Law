from __future__ import annotations

import argparse

from mcp.server.mcpserver import MCPServer

from ai.rag.reranker import RERANK_MODEL, cohere_rerank

server = MCPServer(
    "rerank",
    instructions="Chấm lại mức liên quan giữa câu hỏi và các đoạn văn bằng Cohere rerank.",
)


@server.tool()
def rerank_documents(query: str, documents: list[str], top_n: int = 3) -> dict:
    if not query.strip() or not documents:
        return {"results": [], "error": None}
    ranked = cohere_rerank(query, documents, top_n)
    if ranked is None:
        return {"results": [], "error": "rerank_unavailable"}
    return {"results": [{"index": i, "score": s} for i, s in ranked], "error": None, "model": RERANK_MODEL}


def main(default_port: int = 8200) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=default_port)
    args = ap.parse_args()
    print(f"MCP rerank server: http://{args.host}:{args.port}/mcp")
    server.run(transport="streamable-http", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
