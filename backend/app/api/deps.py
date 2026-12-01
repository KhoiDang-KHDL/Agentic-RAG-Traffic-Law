from __future__ import annotations

import uuid

import httpx
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import limiter
from app.core.security import decode_token
from app.models import ChatSession, User

bearer = HTTPBearer(auto_error=False)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


async def get_current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer),
                           db: AsyncSession = Depends(get_db)) -> User:
    if cred is None:
        raise _unauthorized("Chưa đăng nhập")
    user_id = decode_token(cred.credentials, expected_type="access")
    if user_id is None:
        raise _unauthorized("Token không hợp lệ hoặc đã hết hạn")
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise _unauthorized("Tài khoản không tồn tại hoặc đã bị khóa")
    return user


async def get_owned_session(session_id: uuid.UUID, user: User = Depends(get_current_user),
                            db: AsyncSession = Depends(get_db)) -> ChatSession:
    session = await db.scalar(select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id))
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy phiên chat")
    return session


def _too_many(wait: int) -> HTTPException:
    return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, f"Bạn gửi quá nhanh, thử lại sau {wait} giây",
                         headers={"Retry-After": str(wait)})


async def chat_rate_limit(user: User = Depends(get_current_user)) -> User:
    if wait := await limiter.hit("chat", str(user.id), settings.rate_limit_chat_per_minute):
        raise _too_many(wait)
    return user


async def auth_rate_limit(request: Request) -> None:
    ip = request.client.host if request.client else "unknown"
    if wait := await limiter.hit("auth", ip, settings.rate_limit_auth_per_minute):
        raise _too_many(wait)


def get_ai_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.ai_client
