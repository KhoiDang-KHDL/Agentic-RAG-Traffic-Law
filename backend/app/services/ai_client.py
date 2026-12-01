from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncIterator

import httpx

logger = logging.getLogger(__name__)


class AIServiceError(RuntimeError):
    pass


def _payload(query: str, session_id: uuid.UUID) -> dict:
    return {"query": query, "session_id": str(session_id)}


async def ask(client: httpx.AsyncClient, query: str, session_id: uuid.UUID) -> dict:
    try:
        r = await client.post("/api/v1/chat", json=_payload(query, session_id))
    except httpx.TimeoutException as e:
        raise AIServiceError("AI service xử lý quá lâu, vui lòng thử lại.") from e
    except httpx.HTTPError as e:
        logger.error("Không gọi được AI service: %r", e)
        raise AIServiceError("AI service hiện không khả dụng, vui lòng thử lại sau.") from e
    if r.status_code != 200:
        logger.error("AI service trả %s: %s", r.status_code, r.text[:300])
        raise AIServiceError("AI service gặp lỗi khi xử lý câu hỏi.")
    return r.json()


async def read_sse(response: httpx.Response) -> AsyncIterator[tuple[str, dict | None]]:
    event, data_lines = "message", []
    async for line in response.aiter_lines():
        if line == "":
            if data_lines:
                yield event, json.loads("\n".join(data_lines))
            event, data_lines = "message", []
        elif line.startswith(":"):
            yield "ping", None
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())


async def stream(client: httpx.AsyncClient, query: str, session_id: uuid.UUID) -> AsyncIterator[tuple[str, dict | None]]:
    try:
        async with client.stream("POST", "/api/v1/chat/stream", json=_payload(query, session_id)) as r:
            if r.status_code != 200:
                body = (await r.aread()).decode("utf-8", "replace")
                logger.error("AI service trả %s: %s", r.status_code, body[:300])
                raise AIServiceError("AI service gặp lỗi khi xử lý câu hỏi.")
            async for item in read_sse(r):
                yield item
    except httpx.TimeoutException as e:
        raise AIServiceError("AI service xử lý quá lâu, vui lòng thử lại.") from e
    except httpx.HTTPError as e:
        logger.error("Không gọi được AI service: %r", e)
        raise AIServiceError("AI service hiện không khả dụng, vui lòng thử lại sau.") from e


async def forget(client: httpx.AsyncClient, session_id: uuid.UUID) -> None:
    try:
        await client.delete(f"/api/v1/sessions/{session_id}", timeout=5)
    except httpx.HTTPError as e:
        logger.warning("Không xóa được bộ nhớ phiên %s bên AI service: %r", session_id, e)
