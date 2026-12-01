from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import chat_rate_limit, get_ai_client, get_current_user, get_owned_session
from app.core.database import SessionLocal, get_db
from app.models import ChatMessage, ChatSession, User
from app.schemas.chat import (ChatRequest, ChatResult, MessageOut, SessionCreate, SessionDetail, SessionOut,
                              SessionUpdate)
from app.services import ai_client
from app.services.ai_client import AIServiceError

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Chat"])

META_KEYS = ("primary_intent", "detailed_intents", "sub_queries", "sources", "validation_passed", "errors",
             "elapsed_seconds")


@router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
async def create_session(body: SessionCreate, user: User = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)) -> ChatSession:
    session = ChatSession(user_id=user.id, **({"title": body.title} if body.title else {}))
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(ChatSession).where(ChatSession.user_id == user.id)
                            .order_by(ChatSession.updated_at.desc()).limit(200))
    return rows.all()


@router.get("/sessions/{session_id}", response_model=SessionDetail)
async def get_session(session: ChatSession = Depends(get_owned_session), db: AsyncSession = Depends(get_db)):
    messages = (await db.scalars(select(ChatMessage).where(ChatMessage.session_id == session.id)
                                 .order_by(ChatMessage.created_at))).all()
    return SessionDetail(**SessionOut.model_validate(session).model_dump(),
                         messages=[MessageOut.model_validate(m) for m in messages])


@router.patch("/sessions/{session_id}", response_model=SessionOut)
async def rename_session(body: SessionUpdate, session: ChatSession = Depends(get_owned_session),
                         db: AsyncSession = Depends(get_db)) -> ChatSession:
    session.title = body.title
    await db.commit()
    await db.refresh(session)
    return session


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(session: ChatSession = Depends(get_owned_session), db: AsyncSession = Depends(get_db),
                         ai: httpx.AsyncClient = Depends(get_ai_client)) -> Response:
    session_id = session.id
    await db.delete(session)
    await db.commit()
    await ai_client.forget(ai, session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def make_title(query: str, limit: int = 60) -> str:
    q = " ".join(query.split())
    return q if len(q) <= limit else q[:limit].rsplit(" ", 1)[0] + "…"


async def resolve_session(body: ChatRequest, user: User, db: AsyncSession) -> uuid.UUID:
    if body.session_id:
        owned = await db.scalar(select(ChatSession.id).where(ChatSession.id == body.session_id,
                                                             ChatSession.user_id == user.id))
        if owned is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy phiên chat")
        return owned
    session = ChatSession(user_id=user.id, title=make_title(body.query))
    db.add(session)
    await db.commit()
    return session.id


async def save_turn(db: AsyncSession, session_id: uuid.UUID, query: str, asked_at: datetime,
                    ai_result: dict) -> tuple[ChatMessage, ChatMessage]:
    user_msg = ChatMessage(session_id=session_id, role="user", content=query, created_at=asked_at)
    bot_msg = ChatMessage(session_id=session_id, role="assistant", content=ai_result.get("answer", ""),
                          meta={k: ai_result.get(k) for k in META_KEYS}, created_at=datetime.now(timezone.utc))
    db.add_all([user_msg, bot_msg])
    await db.execute(update(ChatSession).where(ChatSession.id == session_id).values(updated_at=func.now()))
    await db.commit()
    return user_msg, bot_msg


@router.post("/chat", response_model=ChatResult)
async def chat(body: ChatRequest, user: User = Depends(chat_rate_limit), db: AsyncSession = Depends(get_db),
               ai: httpx.AsyncClient = Depends(get_ai_client)) -> ChatResult:
    asked_at = datetime.now(timezone.utc)
    session_id = await resolve_session(body, user, db)
    try:
        result = await ai_client.ask(ai, body.query, session_id)
    except AIServiceError as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))
    user_msg, bot_msg = await save_turn(db, session_id, body.query, asked_at, result)
    return ChatResult(session_id=session_id, user_message=MessageOut.model_validate(user_msg),
                      assistant_message=MessageOut.model_validate(bot_msg))


def sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


@router.post("/chat/stream")
async def chat_stream(body: ChatRequest, user: User = Depends(chat_rate_limit), db: AsyncSession = Depends(get_db),
                      ai: httpx.AsyncClient = Depends(get_ai_client)) -> StreamingResponse:
    asked_at = datetime.now(timezone.utc)
    session_id = await resolve_session(body, user, db)

    async def events() -> AsyncIterator[str]:
        yield sse("session", {"session_id": str(session_id)})
        done = None
        try:
            async for event, data in ai_client.stream(ai, body.query, session_id):
                if event == "ping":
                    yield ": ping\n\n"
                elif event in ("step", "token", "replace", "error"):
                    yield sse(event, data)
                elif event == "done":
                    done = data
        except AIServiceError as e:
            yield sse("error", {"message": str(e)})
            return
        if done is None:
            return
        async with SessionLocal() as save_db:
            user_msg, bot_msg = await save_turn(save_db, session_id, body.query, asked_at, done)
        yield sse("done", {"session_id": str(session_id), "user_message_id": str(user_msg.id),
                           "assistant_message": MessageOut.model_validate(bot_msg).model_dump(mode="json")})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
