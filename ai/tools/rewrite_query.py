from __future__ import annotations

import logging

from langchain_core.messages import HumanMessage, SystemMessage

from ai.infrastructure.llm_router import get_llm

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
Bạn chuyển câu hỏi đời thường về giao thông đường bộ Việt Nam thành câu truy vấn dùng ĐÚNG THUẬT NGỮ trong văn bản
pháp luật (Luật Trật tự, an toàn giao thông đường bộ 2024, Nghị định 168/2024/NĐ-CP...), để tìm kiếm trong kho luật.

Quy tắc:
1. Giữ nguyên ý, KHÔNG thêm tình tiết, con số, loại xe mà câu gốc không có.
2. Thay từ đời thường bằng thuật ngữ luật. Ví dụ:
   - xe máy → xe mô tô, xe gắn máy          - ô tô con → xe ô tô chở người đến 9 chỗ
   - vượt đèn đỏ → không chấp hành hiệu lệnh của đèn tín hiệu giao thông
   - uống rượu bia lái xe → điều khiển xe trên đường mà trong máu hoặc hơi thở có nồng độ cồn
   - không đội mũ bảo hiểm → không đội "mũ bảo hiểm cho người đi mô tô, xe máy"
   - cầm điện thoại khi lái → dùng tay cầm và sử dụng điện thoại khi điều khiển phương tiện
   - chạy quá tốc độ → điều khiển xe chạy quá tốc độ quy định
   - chở 3 (3 người trên 1 xe máy, kể cả người lái) → chở theo 02 người trên xe
   - chở 4 → chở theo từ 03 người trở lên trên xe
   - bằng lái → giấy phép lái xe          - giữ xe → tạm giữ phương tiện
   - đăng kiểm → kiểm định an toàn kỹ thuật và bảo vệ môi trường
3. Chỉ trả về ĐÚNG 1 câu truy vấn. Không giải thích, không dấu ngoặc kép, không xuống dòng.
"""


async def rewrite_query(query: str) -> str:
    try:
        msg = await get_llm("rewrite").ainvoke([SystemMessage(SYSTEM_PROMPT), HumanMessage(query)])
    except Exception as e:
        logger.warning("rewrite_query lỗi (%s) → dùng câu gốc", type(e).__name__)
        return query
    text = msg.text
    text = text.strip().strip('"“”').splitlines()[0].strip() if text.strip() else ""
    return text or query
