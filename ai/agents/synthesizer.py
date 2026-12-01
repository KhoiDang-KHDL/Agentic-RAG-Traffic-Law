from __future__ import annotations

import copy
import json
import logging

from langchain_core.messages import HumanMessage, SystemMessage

from ai.agents.state import AgentState
from ai.infrastructure.llm_router import get_llm

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
Bạn là Trợ lý Pháp luật Giao thông Đường bộ Việt Nam. Bạn nhận KẾT QUẢ ĐÃ PHÂN TÍCH (JSON) và viết câu trả lời cho người dùng.

Quy tắc:
- CHỈ dùng dữ liệu được cung cấp. Không thêm điều luật, con số, mức phạt nào khác. Không suy đoán.
- Giữ NGUYÊN các con số tiền phạt, số điểm, căn cứ pháp lý như trong dữ liệu.
- Viết Markdown, ngắn gọn, đúng trọng tâm, xưng "bạn":
  1. Mở đầu 1–2 câu trả lời thẳng câu hỏi.
  2. Chi tiết theo từng ý (mức phạt nên dùng bảng: Hành vi | Mức phạt | Trừ điểm/Tước bằng | Căn cứ).
  3. Mục "Căn cứ pháp lý" liệt kê các điểm/khoản/Điều + văn bản đã dùng.
- Nếu dữ liệu có missing_info / unresolved_reason: nói rõ còn thiếu gì, mời người dùng bổ sung.
- Không tự thêm lời cảnh báo hay khuyến cáo chung chung (hệ thống sẽ tự thêm khi cần).
"""

DETAIL_FIELDS = {
    "legal_analysis": "PHÂN TÍCH HÀNH VI",
    "sanction_details": "MỨC PHẠT",
    "admin_procedure_details": "THỦ TỤC",
}


def _money(n: int) -> str:
    return f"{n:,}".replace(",", ".") + " đồng"


def _prepare(details: dict) -> dict:
    d = copy.deepcopy({k: v for k, v in details.items() if k not in ("sources", "error")})
    for v in d.get("violations", []):
        v["muc_phat"] = (f"{_money(v['fine_min'])} – {_money(v['fine_max'])}" if v.get("fine_max")
                         else "không phạt tiền")
        for k in ("fine_min", "fine_max", "doc_ref", "amount_verified", "source"):
            v.pop(k, None)
    return d


def build_input(state: AgentState) -> str:
    parts = [f"CÂU HỎI: {state['user_query']}"]
    for field, title in DETAIL_FIELDS.items():
        if state.get(field) and "error" not in state[field]:
            parts.append(f"## {title}\n{json.dumps(_prepare(state[field]), ensure_ascii=False, indent=1)}")
    if len(parts) == 1:
        parts.append("(Không có kết quả phân tích nào.)")
    return "\n\n".join(parts)


def warnings_of(state: AgentState) -> list[str]:
    notes = []
    report = state.get("validation_report") or {}
    if report and not report.get("is_valid", True):
        notes.append("Một số thông tin chưa được hệ thống kiểm chứng đầy đủ với văn bản luật — "
                     "hãy đối chiếu căn cứ pháp lý trước khi sử dụng.")
    if any(d.get("origin") == "web" for d in state.get("retrieved_docs") or []):
        notes.append("Một phần thông tin lấy từ trang web tham khảo, có thể chưa cập nhật theo văn bản mới nhất.")
    if any("error" in (state.get(f) or {}) for f in DETAIL_FIELDS):
        notes.append("Một phần câu hỏi chưa xử lý được do lỗi hệ thống — bạn có thể hỏi lại.")
    return notes


def fallback_answer(state: AgentState) -> str:
    lines = ["Kết quả tra cứu:"]
    for v in (state.get("sanction_details") or {}).get("violations", []):
        pts = f"; trừ {v['license_points']} điểm GPLX" if v.get("license_points") else ""
        lines.append(f"- **{v['violation']}** ({v['vehicle_type']}): {_money(v['fine_min'])} – {_money(v['fine_max'])}"
                     f"{pts}. Căn cứ: {v['legal_basis']}")
    for f in (state.get("legal_analysis") or {}).get("findings", []):
        lines.append(f"- {f['behavior']}: {f['verdict'].replace('_', ' ')}. {f.get('legal_basis', '')}")
    proc = state.get("admin_procedure_details") or {}
    if proc.get("required_documents"):
        lines.append(f"- Hồ sơ {proc.get('procedure_name', '')}: " + "; ".join(proc["required_documents"]))
    return "\n".join(lines) if len(lines) > 1 else "Xin lỗi, hệ thống chưa tìm được câu trả lời cho câu hỏi này."


async def synthesizer_node(state: AgentState) -> dict:
    try:
        msg = await get_llm("synthesizer").ainvoke([SystemMessage(SYSTEM_PROMPT), HumanMessage(build_input(state))])
        answer = msg.text.strip() or fallback_answer(state)
        errors = []
    except Exception as e:
        logger.error("synthesizer lỗi: %s", e)
        answer, errors = fallback_answer(state), [f"synthesizer: {type(e).__name__}"]
    notes = warnings_of(state)
    if notes:
        answer += "\n\n" + "\n".join(f"> ⚠️ {n}" for n in notes)
    return {"final_response": answer, "errors": errors}
