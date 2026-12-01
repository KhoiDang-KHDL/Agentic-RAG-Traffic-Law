import json
import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="backend-test-"))
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["JWT_SECRET_KEY"] = "test-secret-" + "x" * 40
os.environ["RATE_LIMIT_CHAT_PER_MINUTE"] = "5"
os.environ["RATE_LIMIT_AUTH_PER_MINUTE"] = "100"

import httpx
import pytest
from sqlalchemy import event

from app.api.deps import get_ai_client
from app.core.database import Base, engine
from app.core.rate_limit import limiter
from app.main import app


@event.listens_for(engine.sync_engine, "connect")
def _sqlite_fk_on(dbapi_conn, _):
    dbapi_conn.execute("PRAGMA foreign_keys=ON")


class FakeRedis:
    def __init__(self):
        self.data: dict[str, int] = {}

    async def incr(self, key):
        self.data[key] = self.data.get(key, 0) + 1
        return self.data[key]

    async def expire(self, key, seconds):
        return True

    async def aclose(self):
        pass


class FakeAI:
    def __init__(self):
        self.mode = "ok"
        self.calls: list[tuple[str, str, dict | None]] = []

    def result(self, payload: dict) -> dict:
        return {"session_id": payload["session_id"], "answer": f"Trả lời cho: {payload['query']}",
                "primary_intent": "LEGAL_CHAT", "detailed_intents": ["PENALTY_LOOKUP"],
                "sub_queries": [payload["query"]], "validation_passed": True, "errors": [], "elapsed_seconds": 1.0,
                "sources": [{"citation": "Điều 7 khoản 7 — NĐ168", "origin": "local", "url": None, "score": 0.9,
                             "sub_query_idx": 0}]}

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, request.url.path, body))
        if self.mode == "down":
            raise httpx.ConnectError("AI service tắt", request=request)
        if request.method == "DELETE":
            return httpx.Response(200, json={"deleted": True})
        if request.url.path == "/api/v1/chat":
            return httpx.Response(200, json=self.result(body))
        def ev(name, data):
            return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        parts = [ev("session", {"session_id": body["session_id"]}), ": ping\n\n",
                 ev("step", {"node": "orchestrator", "label": "Đã phân loại câu hỏi"})]
        if self.mode == "error_event":
            parts.append(ev("error", {"message": "Lỗi hệ thống khi xử lý câu hỏi."}))
        else:
            answer = self.result(body)["answer"]
            parts += [ev("token", {"text": answer[:5]}), ev("token", {"text": answer[5:]}),
                      ev("done", self.result(body))]
        return httpx.Response(200, content="".join(parts).encode(), headers={"content-type": "text/event-stream"})


@pytest.fixture
async def fake_ai():
    return FakeAI()


@pytest.fixture
async def client(fake_ai):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    limiter._redis = FakeRedis()
    ai_http = httpx.AsyncClient(transport=httpx.MockTransport(fake_ai.handler), base_url="http://ai")
    app.dependency_overrides[get_ai_client] = lambda: ai_http
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
    await ai_http.aclose()


async def register_and_login(client, email="an@example.com", password="matkhau123") -> dict:
    r = await client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def parse_sse(text: str) -> list[tuple[str, dict]]:
    out = []
    for block in text.strip().split("\n\n"):
        lines = block.split("\n")
        name = next((l[6:].strip() for l in lines if l.startswith("event:")), None)
        data = next((l[5:].strip() for l in lines if l.startswith("data:")), None)
        if name:
            out.append((name, json.loads(data)))
    return out
