from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

PrimaryIntent = Literal["GENERAL_CHAT", "OUT_OF_SCOPE", "LEGAL_CHAT"]
DetailedIntent = Literal["BEHAVIOR_ANALYSIS", "PENALTY_LOOKUP", "ADMIN_PROCEDURE"]


class OrchestratorOutput(BaseModel):
    primary_intent: PrimaryIntent = Field(
        description="GENERAL_CHAT: chào hỏi/cảm ơn/hỏi trợ lý là ai. "
                    "OUT_OF_SCOPE: không liên quan giao thông đường bộ Việt Nam. "
                    "LEGAL_CHAT: liên quan luật, xử phạt, thủ tục giao thông đường bộ.")
    detailed_intents: list[DetailedIntent] = Field(
        default_factory=list,
        description="Chỉ khi LEGAL_CHAT, ít nhất 1 phần tử. "
                    "BEHAVIOR_ANALYSIS: hành vi có vi phạm không. "
                    "PENALTY_LOOKUP: mức phạt, trừ điểm, tước bằng, tạm giữ xe. "
                    "ADMIN_PROCEDURE: thủ tục, hồ sơ, giấy tờ, đăng ký, đăng kiểm, đổi bằng.")
    sub_queries: list[str] = Field(
        default_factory=list,
        description="Câu hỏi đã tách: mỗi phần tử là 1 câu hỏi độc lập, đủ nghĩa khi đứng một mình. "
                    "Câu hỏi chỉ có 1 ý → đúng 1 phần tử (giữ nguyên ý câu gốc, đã thay đại từ bằng nội dung cụ thể).")
    reasoning: str = Field(description="1 câu giải thích ngắn vì sao phân loại như vậy.")
