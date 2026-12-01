from __future__ import annotations

import asyncio
import json
import logging
import time

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from ai.infrastructure.config import settings

logger = logging.getLogger(__name__)

SUMMARY_PROMPT = """\
Bạn tóm tắt hội thoại giữa người dùng và Trợ lý Pháp luật Giao thông Đường bộ Việt Nam.
Viết tối đa 5 gạch đầu dòng, tiếng Việt, chỉ giữ thông tin cần để hiểu câu hỏi tiếp theo:
loại xe, hành vi, tình huống người dùng kể; văn bản/Điều/Khoản và mức phạt đã nêu; thủ tục đang hỏi.
Không bịa thêm, không chào hỏi."""

RETRY_REDIS_AFTER = 30.0


class ConversationMemory:
    def __init__(self, redis_url: str | None = None):
        self._url = redis_url or settings.redis_url
        self._redis = None
        self._down_until = 0.0

    async def _client(self):
        if self._redis is not None:
            return self._redis
        if time.monotonic() < self._down_until:
            return None
        try:
            import redis.asyncio as aioredis
            client = aioredis.from_url(self._url, decode_responses=True,
                                       socket_connect_timeout=3, socket_timeout=3)
            await client.ping()
            self._redis = client
            return client
        except Exception as e:
            logger.warning("Redis không dùng được (%s) — tạm chạy KHÔNG có bộ nhớ hội thoại", e)
            self._down_until = time.monotonic() + RETRY_REDIS_AFTER
            return None

    async def _call(self, fn, *args, **kwargs):
        r = await self._client()
        if r is None:
            return None
        try:
            return await getattr(r, fn)(*args, **kwargs)
        except Exception as e:
            logger.warning("Lệnh Redis %s lỗi: %s", fn, e)
            self._redis = None
            self._down_until = time.monotonic() + RETRY_REDIS_AFTER
            return None

    async def ping(self) -> bool:
        return bool(await self._call("ping"))

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None

    @staticmethod
    def _key(session_id: str) -> str:
        return f"conv:{session_id}"

    async def _read(self, session_id: str) -> dict:
        raw = await self._call("get", self._key(session_id))
        if not raw:
            return {"summary": "", "messages": []}
        try:
            data = json.loads(raw)
            return {"summary": data.get("summary", ""), "messages": list(data.get("messages", []))}
        except (json.JSONDecodeError, AttributeError):
            logger.warning("Bộ nhớ phiên %s hỏng → bỏ đi", session_id)
            return {"summary": "", "messages": []}

    async def load(self, session_id: str) -> tuple[str, list[BaseMessage]]:
        data = await self._read(session_id)
        return data["summary"], to_langchain(data["messages"])

    async def get_raw(self, session_id: str) -> dict:
        return await self._read(session_id)

    async def append_turn(self, session_id: str, question: str, answer: str) -> None:
        data = await self._read(session_id)
        limit = settings.memory_answer_max_chars
        short_answer = answer if len(answer) <= limit else answer[:limit] + " …(đã rút gọn)"
        messages = [*data["messages"], {"role": "user", "content": question},
                    {"role": "assistant", "content": short_answer}]
        summary = data["summary"]

        keep = settings.memory_keep_messages
        if len(messages) > max(settings.memory_summarize_after, keep + 2):
            old, recent = messages[:-keep], messages[-keep:]
            new_summary = await summarize(old, summary)
            if new_summary is not None:
                summary, messages = new_summary, recent
            else:
                messages = messages[-2 * settings.memory_summarize_after:]

        payload = json.dumps({"summary": summary, "messages": messages}, ensure_ascii=False)
        await self._call("set", self._key(session_id), payload, ex=settings.memory_ttl_seconds)

    async def clear(self, session_id: str) -> bool:
        return bool(await self._call("delete", self._key(session_id)))


def to_langchain(messages: list[dict]) -> list[BaseMessage]:
    return [HumanMessage(m["content"]) if m.get("role") == "user" else AIMessage(m["content"])
            for m in messages if m.get("content")]


async def summarize(messages: list[dict], old_summary: str = "") -> str | None:
    from ai.infrastructure.llm_router import get_llm
    lines = [f"{'Người dùng' if m['role'] == 'user' else 'Trợ lý'}: {m['content']}" for m in messages]
    text = (f"Tóm tắt trước đó:\n{old_summary}\n\n" if old_summary else "") + "Hội thoại:\n" + "\n".join(lines)
    try:
        msg = await get_llm("memory").ainvoke([SystemMessage(SUMMARY_PROMPT), HumanMessage(text)])
        return msg.text.strip() or None
    except Exception as e:
        logger.error("Tóm tắt hội thoại lỗi: %s", e)
        return None


memory = ConversationMemory()


if __name__ == "__main__":
    async def _demo():
        sid = "demo"
        await memory.clear(sid)
        await memory.append_turn(sid, "Xe máy vượt đèn đỏ phạt bao nhiêu?", "(câu trả lời mẫu 1)")
        await memory.append_turn(sid, "Còn ô tô thì sao?", "(câu trả lời mẫu 2)")
        print("Redis OK:", await memory.ping())
        print(json.dumps(await memory.get_raw(sid), ensure_ascii=False, indent=2))
        summary, msgs = await memory.load(sid)
        print("load →", [f"{m.type}: {m.content[:30]}" for m in msgs])
        print("Đã xóa:", await memory.clear(sid))
        await memory.close()

    asyncio.run(_demo())
