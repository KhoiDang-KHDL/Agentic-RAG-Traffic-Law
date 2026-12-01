from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Path
from fastapi.sse import EventSourceResponse, ServerSentEvent

from ai.agents.graph import build_graph
from ai.infrastructure.config import settings
from ai.infrastructure.memory import memory
from ai.schemas.chat import SESSION_ID_PATTERN, ChatRequest, ChatResponse, Source

logger = logging.getLogger(__name__)
router = APIRouter()

STEP_LABELS = {
    "orchestrator": "Đã phân loại câu hỏi",
    "knowledge": "Đã tra cứu văn bản luật",
    "analyst": "Đã phân tích hành vi",
    "sanction": "Đã tra mức xử phạt",
    "admin_procedure": "Đã tra thủ tục hành chính",
    "validator": "Đã kiểm tra căn cứ",
    "synthesizer": "Đã viết câu trả lời",
}
FALLBACK_ANSWER = "Xin lỗi, hệ thống chưa tạo được câu trả lời. Bạn vui lòng thử lại sau."

_background: set[asyncio.Task] = set()


async def prepare_inputs(req: ChatRequest) -> tuple[str, dict]:
    session_id = req.session_id or uuid.uuid4().hex[:16]
    summary, history = await memory.load(session_id)
    inputs = {"user_query": req.query.strip(), "session_id": session_id,
              "conversation_history": history, "conversation_summary": summary}
    return session_id, inputs


def build_response(session_id: str, state: dict, started: float) -> ChatResponse:
    report = state.get("validation_report") or {}
    sources = [Source(citation=d.get("citation") or d.get("title") or "", origin=d.get("origin", "local"),
                      url=d.get("url"), score=d.get("score"), sub_query_idx=d.get("sub_query_idx", 0))
               for d in state.get("retrieved_docs") or []]
    return ChatResponse(
        session_id=session_id,
        answer=state.get("final_response") or FALLBACK_ANSWER,
        primary_intent=state.get("primary_intent"),
        detailed_intents=state.get("detailed_intents") or [],
        sub_queries=state.get("sub_queries") or [],
        sources=sources,
        validation_passed=report.get("is_valid") if report else None,
        errors=state.get("errors") or [],
        elapsed_seconds=round(time.monotonic() - started, 2),
    )


def remember_later(session_id: str, question: str, answer: str) -> None:
    task = asyncio.create_task(memory.append_turn(session_id, question, answer))
    _background.add(task)
    task.add_done_callback(_background.discard)


async def wait_background_tasks() -> None:
    if _background:
        await asyncio.gather(*_background, return_exceptions=True)


@router.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    started = time.monotonic()
    session_id, inputs = await prepare_inputs(req)
    try:
        async with asyncio.timeout(settings.chat_timeout_seconds):
            state = await build_graph().ainvoke(inputs)
    except TimeoutError:
        raise HTTPException(504, "Hệ thống xử lý quá lâu, vui lòng thử lại.")
    except Exception:
        logger.exception("[%s] Lỗi khi chạy đồ thị", session_id)
        raise HTTPException(500, "Lỗi hệ thống khi xử lý câu hỏi.")
    resp = build_response(session_id, state, started)
    remember_later(session_id, inputs["user_query"], resp.answer)
    return resp


@router.post("/chat/stream", response_class=EventSourceResponse)
async def chat_stream(req: ChatRequest) -> AsyncIterator[ServerSentEvent]:
    started = time.monotonic()
    session_id, inputs = await prepare_inputs(req)
    yield ServerSentEvent(event="session", data={"session_id": session_id})

    streamed: list[str] = []
    state: dict = {}
    try:
        async with asyncio.timeout(settings.chat_timeout_seconds):
            async for mode, data in build_graph().astream(inputs, stream_mode=["updates", "messages", "values"]):
                if mode == "updates":
                    for node in data:
                        if node in STEP_LABELS:
                            yield ServerSentEvent(event="step", data={"node": node, "label": STEP_LABELS[node]})
                elif mode == "messages":
                    chunk, meta = data
                    if meta.get("langgraph_node") == "synthesizer" and chunk.text:
                        streamed.append(chunk.text)
                        yield ServerSentEvent(event="token", data={"text": chunk.text})
                else:
                    state = data
    except TimeoutError:
        yield ServerSentEvent(event="error", data={"message": "Hệ thống xử lý quá lâu, vui lòng thử lại."})
        return
    except Exception:
        logger.exception("[%s] Lỗi khi stream", session_id)
        yield ServerSentEvent(event="error", data={"message": "Lỗi hệ thống khi xử lý câu hỏi."})
        return

    resp = build_response(session_id, state, started)
    sent = "".join(streamed).strip()
    if resp.answer.startswith(sent):
        if tail := resp.answer[len(sent):]:
            yield ServerSentEvent(event="token", data={"text": tail})
    else:
        yield ServerSentEvent(event="replace", data={"text": resp.answer})
    remember_later(session_id, inputs["user_query"], resp.answer)
    yield ServerSentEvent(event="done", data=resp)


SessionId = Path(..., pattern=SESSION_ID_PATTERN)


@router.get("/sessions/{session_id}")
async def get_session(session_id: str = SessionId) -> dict:
    return {"session_id": session_id, **await memory.get_raw(session_id)}


@router.delete("/sessions/{session_id}")
async def clear_session(session_id: str = SessionId) -> dict:
    return {"session_id": session_id, "deleted": await memory.clear(session_id)}
