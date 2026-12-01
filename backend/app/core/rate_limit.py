from __future__ import annotations

import logging
import time

from app.core.config import settings

logger = logging.getLogger(__name__)
RETRY_REDIS_AFTER = 30.0


class RateLimiter:
    def __init__(self, redis_url: str | None = None, client=None):
        self._url = redis_url or settings.redis_url
        self._redis = client
        self._down_until = 0.0

    async def _client(self):
        if self._redis is not None:
            return self._redis
        if time.monotonic() < self._down_until:
            return None
        try:
            import redis.asyncio as aioredis
            client = aioredis.from_url(self._url, socket_connect_timeout=3, socket_timeout=3)
            await client.ping()
            self._redis = client
            return client
        except Exception as e:
            logger.warning("Rate limit tạm tắt — Redis không dùng được: %s", e)
            self._down_until = time.monotonic() + RETRY_REDIS_AFTER
            return None

    async def hit(self, group: str, subject: str, limit: int) -> int:
        r = await self._client()
        if r is None:
            return 0
        window = int(time.time() // 60)
        key = f"rl:{group}:{subject}:{window}"
        try:
            count = await r.incr(key)
            if count == 1:
                await r.expire(key, 60)
        except Exception as e:
            logger.warning("Rate limit lỗi Redis: %s", e)
            self._redis, self._down_until = None, time.monotonic() + RETRY_REDIS_AFTER
            return 0
        if count > limit:
            return 60 - int(time.time()) % 60
        return 0

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None


limiter = RateLimiter()
