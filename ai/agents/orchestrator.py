from __future__ import annotations

import logging

from langchain_core.messages import HumanMessage, SystemMessage

from ai.agents.state import AgentState
from ai.infrastructure.llm_router import get_llm
from ai.schemas.orchestrator import OrchestratorOutput

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
Bạn là bộ phận tiếp nhận của Trợ lý Pháp luật Giao thông Đường bộ Việt Nam.
Nhiệm vụ DUY NHẤT: phân tích câu hỏi thành dữ liệu có cấu trúc để chuyển cho các bộ phận chuyên môn. KHÔNG trả lời câu hỏi.

1) primary_intent
- GENERAL_CHAT: chào hỏi, cảm ơn, tạm biệt, hỏi trợ lý là ai / làm được gì.
- OUT_OF_SCOPE: không liên quan giao thông đường bộ Việt Nam (nấu ăn, lập trình, luật hình sự, đất đai, hôn nhân...).
- LEGAL_CHAT: mọi câu hỏi về giao thông đường bộ: quy tắc, vi phạm, mức phạt, trừ điểm/tước bằng, giấy phép lái xe,
  đăng ký, đăng kiểm, biển số, phí, lệ phí, thủ tục...

2) detailed_intents (chỉ khi LEGAL_CHAT, chọn MỘT HOẶC NHIỀU)
- BEHAVIOR_ANALYSIS: cần xét một hành vi/tình huống cụ thể có vi phạm không. VD "tôi rẽ trái ở chỗ có biển cấm thì sao".
- PENALTY_LOOKUP: hỏi chế tài: phạt bao nhiêu, trừ mấy điểm, tước bằng, tạm giữ xe.
- ADMIN_PROCEDURE: hỏi thủ tục, hồ sơ, giấy tờ, thời hạn, lệ phí: đổi/cấp bằng, đăng ký xe, đăng kiểm...
Hỏi cả "có vi phạm không" lẫn "phạt bao nhiêu" → chọn cả BEHAVIOR_ANALYSIS và PENALTY_LOOKUP.

3) sub_queries
- Câu hỏi chứa ≥ 2 hành vi hoặc ≥ 2 nội dung độc lập → tách thành nhiều câu, mỗi câu tự đủ nghĩa.
  VD "Xe máy chở 3 và vượt đèn đỏ bị phạt bao nhiêu?" →
  ["Xe máy chở 3 người bị phạt bao nhiêu?", "Xe máy vượt đèn đỏ bị phạt bao nhiêu?"]
- Câu hỏi 1 ý → đúng 1 phần tử. Nếu câu hỏi dùng "nó", "lỗi đó"... thì thay bằng nội dung cụ thể từ lịch sử hội thoại.
- GIỮ NGUYÊN cách nói của người dùng trong từng câu con (vd "chở 3" giữ là "chở 3", không đổi thành "chở 3 người"):
  không diễn giải, không thêm số liệu. Việc đổi sang thuật ngữ luật do bộ phận khác làm.
- GENERAL_CHAT / OUT_OF_SCOPE → sub_queries = [câu hỏi gốc].
"""

GREETING_RESPONSE = (
    "Xin chào! Tôi là Trợ lý Pháp luật Giao thông Đường bộ Việt Nam. Tôi có thể giúp bạn tra cứu mức xử phạt, "
    "phân tích một tình huống giao thông có vi phạm hay không, và hướng dẫn thủ tục về giấy phép lái xe, "
    "đăng ký, đăng kiểm xe. Bạn cần hỏi gì?"
)
OUT_OF_SCOPE_RESPONSE = (
    "Xin lỗi, câu hỏi này nằm ngoài phạm vi của tôi. Tôi chỉ hỗ trợ các vấn đề về Luật Giao thông Đường bộ Việt Nam: "
    "xử phạt vi phạm, phân tích tình huống khi tham gia giao thông, và thủ tục giấy phép lái xe, đăng ký, đăng kiểm xe."
)


def build_context(state: AgentState, max_messages: int = 6) -> str:
    parts = []
    if state.get("conversation_summary"):
        parts.append(f"Tóm tắt hội thoại trước:\n{state['conversation_summary']}")
    history = list(state.get("conversation_history") or [])[-max_messages:]
    if history:
        lines = [f"{'Người dùng' if m.type == 'human' else 'Trợ lý'}: {m.content}" for m in history]
        parts.append("Hội thoại gần đây:\n" + "\n".join(lines))
    parts.append(f"Câu hỏi mới: {state['user_query']}")
    return "\n\n".join(parts)


async def orchestrator_node(state: AgentState) -> dict:
    query = state["user_query"]
    try:
        out: OrchestratorOutput = await get_llm("orchestrator", schema=OrchestratorOutput).ainvoke(
            [SystemMessage(SYSTEM_PROMPT), HumanMessage(build_context(state))])
    except Exception as e:
        logger.error("Orchestrator lỗi: %s", e)
        return {"primary_intent": "LEGAL_CHAT", "detailed_intents": ["BEHAVIOR_ANALYSIS", "PENALTY_LOOKUP"],
                "sub_queries": [query], "orchestrator_reasoning": "fallback do lỗi LLM",
                "errors": [f"orchestrator: {type(e).__name__}"]}

    sub_queries = [q.strip() for q in out.sub_queries if q.strip()] or [query]
    result = {"primary_intent": out.primary_intent, "sub_queries": sub_queries,
              "orchestrator_reasoning": out.reasoning, "retry_count": 0}

    if out.primary_intent == "GENERAL_CHAT":
        return {**result, "detailed_intents": [], "final_response": GREETING_RESPONSE}
    if out.primary_intent == "OUT_OF_SCOPE":
        return {**result, "detailed_intents": [], "final_response": OUT_OF_SCOPE_RESPONSE}

    intents = list(dict.fromkeys(out.detailed_intents)) or ["BEHAVIOR_ANALYSIS"]
    logger.info("Orchestrator: %s %s | %d câu con", out.primary_intent, intents, len(sub_queries))
    return {**result, "detailed_intents": intents}
