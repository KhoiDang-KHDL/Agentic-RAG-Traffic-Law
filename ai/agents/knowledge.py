from __future__ import annotations

import asyncio
import logging
import sys

from ai.agents.state import AgentState
from ai.tools.legal_search import search_law
from ai.tools.rewrite_query import rewrite_query

logger = logging.getLogger(__name__)


def citation_of(doc: dict) -> str:
    if doc.get("origin") == "web":
        return f"{doc.get('title', '')} ({doc.get('url', '')})"
    art = doc.get("article_no")
    label = f"Điều {art}" if art else doc.get("article", "")
    if doc.get("clause_no"):
        label += f" khoản {doc['clause_no']}"
    return f"{label} — {doc.get('file_name', doc.get('file_id', ''))}"


async def _one(idx: int, query: str, allow_web: bool) -> tuple[list[dict], dict]:
    rewritten = await rewrite_query(query)
    res = await search_law(rewritten, allow_web=allow_web)
    docs = []
    for d in res["local"] + res["web"]:
        d = {**d, "sub_query_idx": idx, "citation": citation_of(d)}
        docs.append(d)
    log = {"sub_query_idx": idx, "query": query, "rewritten": rewritten, "top_score": res["top_score"],
           "reason": res["reason"], "used_web": res["used_web"], "n_docs": len(docs)}
    return docs, log


async def knowledge_node(state: AgentState) -> dict:
    sub_queries = state.get("sub_queries") or [state["user_query"]]
    allow_web = state.get("retry_count", 0) == 0
    results = await asyncio.gather(*(_one(i, q, allow_web) for i, q in enumerate(sub_queries)),
                                   return_exceptions=True)
    docs, logs, errors = [], [], []
    for i, r in enumerate(results):
        if isinstance(r, Exception):
            logger.error("knowledge lỗi ở câu con %d: %s", i, r)
            errors.append(f"knowledge[{i}]: {type(r).__name__}")
            continue
        docs.extend(r[0])
        logs.append(r[1])
    return {"retrieved_docs": docs, "retrieval_log": logs, "errors": errors}


async def _demo(question: str) -> None:
    from ai.agents.orchestrator import orchestrator_node
    from ai.agents.state import merge_docs
    state: dict = {"user_query": question}
    state.update(await orchestrator_node(state))
    print(f"intent: {state['primary_intent']} {state.get('detailed_intents')}")
    print(f"câu con: {state['sub_queries']}")
    if state["primary_intent"] != "LEGAL_CHAT":
        print("trả lời ngay:", state["final_response"])
        return
    out = await knowledge_node(state)
    for log in out["retrieval_log"]:
        score = f"{log['top_score']:.3f}" if log["top_score"] is not None else "-"
        print(f"\n[{log['sub_query_idx']}] {log['query']}\n    viết lại: {log['rewritten']}\n"
              f"    điểm cao nhất: {score} → {log['reason']} | web: {log['used_web']}")
    for d in merge_docs([], out["retrieved_docs"]):
        score = f"{d['score']:.3f}" if d.get("score") is not None else "  -  "
        print(f"  [{d['sub_query_idx']}] {score} {d['origin']:5} {d['citation'][:95]}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    asyncio.run(_demo(" ".join(sys.argv[1:]) or "Xe máy chở 3 và vượt đèn đỏ thì bị phạt bao nhiêu?"))
