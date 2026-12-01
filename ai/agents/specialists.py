from __future__ import annotations

import asyncio
import json
import logging
import sys

from langchain_core.messages import HumanMessage, SystemMessage

from ai.agents.context import format_docs, full_clause_text, retry_feedback
from ai.agents.state import AgentState
from ai.infrastructure.llm_router import get_llm
from ai.schemas.specialists import AnalystOutput, ProcedureOutput, SanctionOutput

logger = logging.getLogger(__name__)

COMMON_RULES = """\
QUY TẮC CHUNG (bắt buộc):
- CHỈ dùng thông tin trong phần TÀI LIỆU bên dưới. Không dùng hiểu biết riêng, không bịa số tiền, số điều.
- Mỗi kết luận phải ghi số thứ tự tài liệu [n] đã dùng (trường doc_ref / doc_refs).
- Tài liệu ghi "nguồn: WEB" chỉ để tham khảo, có thể đã hết hiệu lực; ưu tiên văn bản luật trong kho.
- Trong luật: "xe máy" thường được gọi là "xe mô tô, xe gắn máy"; "ô tô" là "xe ô tô".
- Cách nói đời thường "chở 3" = 3 người trên xe kể cả người lái = luật gọi là "chở theo 02 người";
  "chở 4" = "chở theo từ 03 người trở lên".
- Phạt bổ sung, TRỪ ĐIỂM giấy phép lái xe, tước giấy phép lái xe thường nằm ở các khoản cuối Điều
  ("Ngoài việc bị áp dụng hình thức xử phạt ... còn bị ..."), dẫn chiếu ngược "điểm x khoản y Điều này":
  hãy đối chiếu đúng điểm/khoản của hành vi để lấy số điểm bị trừ, thời hạn tước.
"""

ANALYST_PROMPT = COMMON_RULES + """
VAI TRÒ: chuyên viên phân tích hành vi. Với MỖI hành vi trong câu hỏi, xét xem có vi phạm không:
- Đối chiếu hành vi với đúng điểm/khoản trong tài liệu; nêu căn cứ.
- Xét trường hợp loại trừ: tình thế cấp thiết (vd nhường đường xe cứu thương), làm theo hiệu lệnh người điều khiển giao thông,
  sự kiện bất khả kháng → "khong_vi_pham".
- Thiếu dữ kiện làm thay đổi kết luận (loại xe, có biển báo không...) → "chua_du_thong_tin" và ghi vào missing_info.
"""

SANCTION_PROMPT = COMMON_RULES + """
VAI TRÒ: chuyên viên tra cứu chế tài. Với MỖI hành vi được hỏi, trích đúng mức phạt trong tài liệu:
- Câu hỏi nói rõ loại xe → chỉ lấy mức phạt của loại xe đó. Không nói loại xe → liệt kê mỗi loại xe tìm thấy 1 phần tử.
- Mỗi hành vi khác nhau là 1 phần tử riêng, không gộp.
- fine_min / fine_max: số nguyên VNĐ, lấy NGUYÊN VĂN từ câu "Phạt tiền từ ... đồng đến ... đồng" của khoản chứa hành vi.
- legal_basis ghi đủ điểm, khoản, Điều, văn bản. Có trừ điểm / tước giấy phép lái xe / tạm giữ xe thì ghi vào các trường tương ứng.
- Chỉ khi tài liệu hoàn toàn không có mức phạt cho hành vi → để violations rỗng và ghi unresolved_reason.
"""

PROCEDURE_PROMPT = COMMON_RULES + """
VAI TRÒ: chuyên viên hướng dẫn thủ tục hành chính. Trích từ tài liệu: tên thủ tục, hồ sơ cần chuẩn bị,
các bước thực hiện theo thứ tự, nơi nộp, lệ phí, thời hạn giải quyết, căn cứ pháp lý.
Mục nào tài liệu không có thì để trống / null — KHÔNG tự điền theo hiểu biết riêng.
Tài liệu có nhiều trường hợp khác nhau (công dân Việt Nam, người nước ngoài, giấy phép quân sự, Công an...) mà câu hỏi
không nói rõ → trình bày trường hợp phổ biến nhất (công dân Việt Nam) trước, và ghi rõ giấy tờ nào chỉ áp dụng cho trường hợp nào
(vd "(chỉ với người nước ngoài) Bản dịch giấy phép lái xe...").
"""


def _human_message(state: AgentState, agent: str) -> tuple[str, list[dict]]:
    sub_queries = state.get("sub_queries") or [state["user_query"]]
    docs_text, numbered = format_docs(state.get("retrieved_docs") or [], sub_queries)
    rewritten = {log["sub_query_idx"]: log["rewritten"] for log in state.get("retrieval_log") or []}
    questions = "\n".join(f"- {q}" + (f"\n  (theo thuật ngữ luật: {rewritten[i]})" if rewritten.get(i, q) != q else "")
                          for i, q in enumerate(sub_queries))
    feedback = retry_feedback(state, agent)
    msg = (f"CÂU HỎI GỐC: {state['user_query']}\nCÁC Ý CẦN TRẢ LỜI:\n{questions}\n\n"
           f"TÀI LIỆU:\n{docs_text}" + (f"\n\n{feedback}" if feedback else ""))
    return msg, numbered


async def _run(state: AgentState, role: str, schema, prompt: str):
    msg, numbered = _human_message(state, role)
    out = await get_llm(role, schema=schema).ainvoke([SystemMessage(prompt), HumanMessage(msg)])
    sources = [d.get("citation", "") for d in numbered]
    return out, numbered, sources


def _money(n: int) -> str:
    return f"{n:,}".replace(",", ".")


async def analyst_node(state: AgentState) -> dict:
    try:
        out, _, sources = await _run(state, "analyst", AnalystOutput, ANALYST_PROMPT)
    except Exception as e:
        logger.error("analyst lỗi: %s", e)
        return {"legal_analysis": {"error": type(e).__name__}, "errors": [f"analyst: {type(e).__name__}"]}
    return {"legal_analysis": {**out.model_dump(), "sources": sources}}


async def sanction_node(state: AgentState) -> dict:
    try:
        out, numbered, sources = await _run(state, "sanction", SanctionOutput, SANCTION_PROMPT)
    except Exception as e:
        logger.error("sanction lỗi: %s", e)
        return {"sanction_details": {"error": type(e).__name__}, "errors": [f"sanction: {type(e).__name__}"]}

    violations = []
    for v in out.violations:
        item = v.model_dump()
        ok_ref = 1 <= v.doc_ref <= len(numbered)
        body = full_clause_text(numbered[v.doc_ref - 1]) if ok_ref else ""
        if v.fine_max > 0:
            item["amount_verified"] = ok_ref and _money(v.fine_min) in body and _money(v.fine_max) in body
        else:
            item["amount_verified"] = ok_ref
        item["source"] = sources[v.doc_ref - 1] if ok_ref else ""
        violations.append(item)
    return {"sanction_details": {"violations": violations, "unresolved_reason": out.unresolved_reason,
                                 "sources": sources}}


async def admin_procedure_node(state: AgentState) -> dict:
    try:
        out, _, sources = await _run(state, "admin_procedure", ProcedureOutput, PROCEDURE_PROMPT)
    except Exception as e:
        logger.error("admin_procedure lỗi: %s", e)
        return {"admin_procedure_details": {"error": type(e).__name__},
                "errors": [f"admin_procedure: {type(e).__name__}"]}
    return {"admin_procedure_details": {**out.model_dump(), "sources": sources}}


NODES_BY_INTENT = {
    "BEHAVIOR_ANALYSIS": ("analyst", analyst_node),
    "PENALTY_LOOKUP": ("sanction", sanction_node),
    "ADMIN_PROCEDURE": ("admin_procedure", admin_procedure_node),
}


async def _demo(question: str) -> None:
    from ai.agents.knowledge import knowledge_node
    from ai.agents.orchestrator import orchestrator_node
    from ai.agents.state import merge_docs
    state: dict = {"user_query": question}
    state.update(await orchestrator_node(state))
    print(f"intent: {state['primary_intent']} {state.get('detailed_intents')} | câu con: {state['sub_queries']}")
    if state["primary_intent"] != "LEGAL_CHAT":
        print(state["final_response"])
        return
    k = await knowledge_node(state)
    state["retrieved_docs"] = merge_docs([], k["retrieved_docs"])
    jobs = [NODES_BY_INTENT[i] for i in state["detailed_intents"]]
    results = await asyncio.gather(*(fn(state) for _, fn in jobs))
    for (name, _), res in zip(jobs, results):
        print(f"\n===== {name} =====")
        print(json.dumps(res, ensure_ascii=False, indent=2)[:3000])


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    asyncio.run(_demo(" ".join(sys.argv[1:]) or "Xe máy chở 3 và vượt đèn đỏ bị phạt bao nhiêu?"))
