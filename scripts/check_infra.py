import asyncio
import os
import sys

import asyncpg
import redis.asyncio as aioredis
from dotenv import load_dotenv
from qdrant_client import AsyncQdrantClient

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")


async def check_postgres() -> str:
    url = DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
    if not url:
        raise RuntimeError("Thiếu DATABASE_URL trong .env")
    conn = await asyncpg.connect(url, timeout=5)
    try:
        version = await conn.fetchval("SHOW server_version")
        db = await conn.fetchval("SELECT current_database()")
        return f"PostgreSQL {version}, database '{db}'"
    finally:
        await conn.close()


async def check_redis() -> str:
    client = aioredis.from_url(REDIS_URL, socket_timeout=5)
    try:
        await client.set("healthcheck", "ok", ex=10)
        value = await client.get("healthcheck")
        info = await client.info("server")
        return f"Redis {info['redis_version']}, ghi/đọc thử: {value.decode()}"
    finally:
        await client.aclose()


async def check_qdrant() -> str:
    client = AsyncQdrantClient(url=QDRANT_URL, timeout=5)
    try:
        info = await client.info()
        collections = await client.get_collections()
        names = [c.name for c in collections.collections] or ["(chưa có)"]
        return f"Qdrant {info.version}, collections: {', '.join(names)}"
    finally:
        await client.close()


async def main() -> int:
    checks = {"Postgres": check_postgres, "Redis": check_redis, "Qdrant": check_qdrant}
    results = await asyncio.gather(*(fn() for fn in checks.values()), return_exceptions=True)

    all_ok = True
    for name, result in zip(checks, results):
        if isinstance(result, Exception):
            all_ok = False
            print(f"[LỖI] {name:<8} {type(result).__name__}: {result}")
        else:
            print(f"[OK]  {name:<8} {result}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
