from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from langchain_core.messages import BaseMessage

from ai.infrastructure.config import settings


def doc_key(doc: dict) -> str:
    return doc.get("chunk_id") or doc.get("url") or doc.get("text", "")[:200]


def _score(doc: dict) -> float:
    return doc["score"] if doc.get("score") is not None else -1.0


def merge_docs(existing: list[dict] | None, new: list[dict] | None) -> list[dict]:
    best: dict[str, dict] = {}
    for d in [*(existing or []), *(new or [])]:
        k = doc_key(d)
        if k not in best or _score(d) > _score(best[k]):
            best[k] = d

    by_sub: dict[int, list[dict]] = {}
    for d in best.values():
        by_sub.setdefault(d.get("sub_query_idx", 0), []).append(d)

    out: list[dict] = []
    for idx in sorted(by_sub):
        docs = sorted(by_sub[idx], key=lambda d: (d.get("origin") != "local", -_score(d)))
        out.extend(docs[: settings.knowledge_top_k + 3])
    return out


def append_unique(existing: list[str] | None, new: list[str] | None) -> list[str]:
    out = list(existing or [])
    out += [e for e in (new or []) if e not in out]
    return out


class AgentState(TypedDict, total=False):
    user_query: str
    session_id: str
    conversation_history: list[BaseMessage]
    conversation_summary: str

    primary_intent: str
    detailed_intents: list[str]
    sub_queries: list[str]
    orchestrator_reasoning: str

    retrieved_docs: Annotated[list[dict], merge_docs]
    retrieval_log: Annotated[list[dict], operator.add]

    legal_analysis: dict[str, Any]
    sanction_details: dict[str, Any]
    admin_procedure_details: dict[str, Any]

    validation_report: dict[str, Any]
    retry_count: int

    final_response: str

    errors: Annotated[list[str], append_unique]
