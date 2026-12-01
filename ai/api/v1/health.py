from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ai.infrastructure.config import settings
from ai.infrastructure.memory import memory

logger = logging.getLogger(__name__)
router = APIRouter()


def _qdrant_status() -> dict:
    from qdrant_client import QdrantClient
    try:
        client = QdrantClient(url=settings.qdrant_url, timeout=3)
        info = client.get_collection(settings.qdrant_collection)
        return {"ok": True, "collection": settings.qdrant_collection, "points": info.points_count}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}


@router.get("/health")
async def readiness():
    qdrant = await asyncio.to_thread(_qdrant_status)
    redis_ok = await memory.ping()
    keys = {name: bool(settings.secret(getattr(settings, f"{name}_api_key")))
            for name in ("gemini", "cohere", "tavily", "deepseek")}

    if not qdrant["ok"] or not keys["gemini"]:
        status, code = "unavailable", 503
    elif not redis_ok or not keys["cohere"] or not keys["tavily"]:
        status, code = "degraded", 200
    else:
        status, code = "ok", 200
    body = {"status": status, "qdrant": qdrant, "redis": {"ok": redis_ok}, "api_keys": keys}
    return JSONResponse(body, status_code=code)
