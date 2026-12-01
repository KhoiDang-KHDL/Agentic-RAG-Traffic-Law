from __future__ import annotations

import asyncio
import logging
import sys
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI

from ai.api.v1 import router as api_v1_router
from ai.api.v1.chat import wait_background_tasks
from ai.infrastructure.config import settings
from ai.infrastructure.memory import memory

if sys.platform.startswith("win"):
    sys.stdout.reconfigure(encoding="utf-8")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
for noisy in ("httpx", "httpx2", "google_genai", "langchain_google_genai", "sentence_transformers"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
logger = logging.getLogger("ai.main")


def prewarm() -> None:
    t0 = time.monotonic()
    try:
        from ai.rag.hybrid_retrieval import get_retriever
        get_retriever()
        logger.info("Đã nạp retriever (%.1fs)", time.monotonic() - t0)
    except Exception as e:
        logger.warning("Nạp sẵn retriever lỗi: %s", e)
    from ai.agents.graph import build_graph
    build_graph()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.ai_prewarm:
        await asyncio.to_thread(prewarm)
    logger.info("AI service sẵn sàng")
    yield
    await wait_background_tasks()
    await memory.close()


app = FastAPI(
    title="Traffic Law AI Service",
    description="Agentic RAG hỏi đáp Luật Giao thông Đường bộ Việt Nam",
    version="0.10.0",
    lifespan=lifespan,
)
app.include_router(api_v1_router, prefix="/api/v1")


@app.get("/health", tags=["System"])
async def liveness() -> dict:
    return {"status": "alive"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("ai.main:app", host="127.0.0.1", port=8001)
