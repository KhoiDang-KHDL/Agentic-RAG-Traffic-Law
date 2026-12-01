from __future__ import annotations

from pydantic import BaseModel, Field

SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000, description="Câu hỏi của người dùng")
    session_id: str | None = Field(
        None, pattern=SESSION_ID_PATTERN,
        description="Mã phiên để nhớ ngữ cảnh. Bỏ trống → tạo phiên mới (xem session_id trong kết quả).")


class Source(BaseModel):
    citation: str
    origin: str
    url: str | None = None
    score: float | None = None
    sub_query_idx: int = 0


class ChatResponse(BaseModel):
    session_id: str
    answer: str
    primary_intent: str | None = None
    detailed_intents: list[str] = []
    sub_queries: list[str] = []
    sources: list[Source] = []
    validation_passed: bool | None = None
    errors: list[str] = []
    elapsed_seconds: float
