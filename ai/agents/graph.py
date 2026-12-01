from __future__ import annotations

import argparse
import asyncio
import logging
import time
from functools import lru_cache

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from ai.agents.knowledge import knowledge_node
from ai.agents.orchestrator import orchestrator_node
from ai.agents.specialists import NODES_BY_INTENT
from ai.agents.state import AgentState
from ai.agents.synthesizer import synthesizer_node
from ai.agents.validator import validator_node
from ai.infrastructure.config import settings

logger = logging.getLogger(__name__)
SPECIALISTS = [name for name, _ in NODES_BY_INTENT.values()]


def route_after_orchestrator(state: AgentState) -> str:
    return "knowledge" if state.get("primary_intent") == "LEGAL_CHAT" else END


def route_after_knowledge(state: AgentState):
    targets = [NODES_BY_INTENT[i][0] for i in state.get("detailed_intents") or [] if i in NODES_BY_INTENT]
    return [Send(t, state) for t in targets] or "synthesizer"


def route_after_validator(state: AgentState):
    report = state.get("validation_report") or {}
    if report.get("is_valid", True) or state.get("retry_count", 0) > settings.agent_max_retries:
        return "synthesizer"
    failed = list(dict.fromkeys(i["agent"] for i in report.get("issues", [])))
    logger.info("Chạy lại: %s (lần thử %d)", failed, state.get("retry_count", 0))
    return [Send(a, state) for a in failed]


@lru_cache(maxsize=1)
def build_graph():
    g = StateGraph(AgentState)
    g.add_node("orchestrator", orchestrator_node)
    g.add_node("knowledge", knowledge_node)
    for name, fn in NODES_BY_INTENT.values():
        g.add_node(name, fn)
    g.add_node("validator", validator_node)
    g.add_node("synthesizer", synthesizer_node)

    g.add_edge(START, "orchestrator")
    g.add_conditional_edges("orchestrator", route_after_orchestrator, ["knowledge", END])
    g.add_conditional_edges("knowledge", route_after_knowledge, [*SPECIALISTS, "synthesizer"])
    for name in SPECIALISTS:
        g.add_edge(name, "validator")
    g.add_conditional_edges("validator", route_after_validator, [*SPECIALISTS, "synthesizer"])
    g.add_edge("synthesizer", END)
    return g.compile()


async def ask(question: str, stream: bool = False, history: list | None = None) -> dict:
    graph = build_graph()
    inputs = {"user_query": question, "conversation_history": history or []}
    if not stream:
        return await graph.ainvoke(inputs)
    final: dict = {}
    async for mode, data in graph.astream(inputs, stream_mode=["messages", "values"]):
        if mode == "messages":
            chunk, meta = data
            if meta.get("langgraph_node") == "synthesizer" and chunk.text:
                print(chunk.text, end="", flush=True)
        else:
            final = data
    print()
    return final


def _summary(state: dict, seconds: float) -> None:
    print(f"\n--- {seconds:.1f}s | intent: {state.get('primary_intent')} {state.get('detailed_intents', [])} "
          f"| câu con: {len(state.get('sub_queries', []))} | tài liệu: {len(state.get('retrieved_docs', []))}")
    report = state.get("validation_report") or {}
    if report:
        print(f"--- validator: {'ĐẠT' if report['is_valid'] else 'CHƯA ĐẠT'} (lần {report['attempt']}) "
              + "; ".join(f"{i['agent']}: {i['message'][:70]}" for i in report.get("issues", [])))
    if state.get("errors"):
        print("--- errors:", state["errors"])


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="*")
    ap.add_argument("--stream", action="store_true")
    args = ap.parse_args()
    q = " ".join(args.question) or "Xe máy chở 3 và vượt đèn đỏ bị phạt bao nhiêu?"
    t0 = time.time()
    result = asyncio.run(ask(q, stream=args.stream))
    if not args.stream:
        print(result.get("final_response", ""))
    _summary(result, time.time() - t0)
