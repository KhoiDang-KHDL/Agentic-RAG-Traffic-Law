from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import auth, chat
from app.core.config import settings
from app.core.database import engine
from app.core.rate_limit import limiter

if sys.platform.startswith("win"):
    sys.stdout.reconfigure(encoding="utf-8")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.ai_client = httpx.AsyncClient(base_url=settings.ai_service_url,
                                            timeout=httpx.Timeout(settings.ai_timeout_seconds, connect=5))
    yield
    await app.state.ai_client.aclose()
    await limiter.close()
    await engine.dispose()


app = FastAPI(title="Traffic Law Backend", description="Đăng nhập JWT, lưu lịch sử chat, chuyển tiếp tới AI service",
              version="0.11.0", lifespan=lifespan)

app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=False,
                   allow_methods=["*"], allow_headers=["Authorization", "Content-Type"])

app.include_router(auth.router, prefix="/api/v1")
app.include_router(chat.router, prefix="/api/v1")


@app.get("/health", tags=["System"])
async def health() -> dict:
    db_ok = ai_ok = False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception as e:
        logging.getLogger(__name__).warning("Postgres lỗi: %s", e)
    try:
        ai_ok = (await app.state.ai_client.get("/health", timeout=3)).status_code == 200
    except httpx.HTTPError:
        pass
    return {"status": "ok" if db_ok and ai_ok else "degraded", "database": db_ok, "ai_service": ai_ok}
