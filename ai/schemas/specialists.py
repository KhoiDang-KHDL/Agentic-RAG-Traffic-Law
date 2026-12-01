from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class BehaviorFinding(BaseModel):
    behavior: str = Field(description="Hành vi được xét, viết ngắn gọn")
    verdict: Literal["vi_pham", "khong_vi_pham", "chua_du_thong_tin"] = Field(
        description="vi_pham / khong_vi_pham (vd có tình thế cấp thiết, làm theo hiệu lệnh CSGT) / chua_du_thong_tin")
    legal_basis: str = Field(default="", description="Điểm/khoản/Điều + tên văn bản quy định hành vi, rỗng nếu tài liệu không có")
    doc_refs: list[int] = Field(default_factory=list, description="Số thứ tự [n] các tài liệu đã dùng")
    explanation: str = Field(description="2–4 câu lập luận, chỉ dựa trên tài liệu")


class AnalystOutput(BaseModel):
    situation: str = Field(description="Tóm tắt tình huống người dùng mô tả (loại xe, nơi chốn, tình tiết)")
    findings: list[BehaviorFinding] = Field(default_factory=list, description="Mỗi hành vi 1 phần tử")
    missing_info: list[str] = Field(default_factory=list,
                                    description="Thông tin còn thiếu làm thay đổi kết luận (vd loại xe chưa rõ)")


class Violation(BaseModel):
    vehicle_type: str = Field(description="Loại phương tiện áp dụng, đúng như trong luật")
    violation: str = Field(description="Tên hành vi vi phạm theo đúng chữ trong luật")
    legal_basis: str = Field(description="Điểm, khoản, Điều, văn bản. VD: Điểm c khoản 7 Điều 7 Nghị định 168/2024/NĐ-CP")
    doc_ref: int = Field(description="Số thứ tự [n] của tài liệu chứa mức phạt này")
    fine_min: int = Field(description="Mức phạt tiền thấp nhất, số nguyên VNĐ, 0 nếu không phạt tiền")
    fine_max: int = Field(description="Mức phạt tiền cao nhất, số nguyên VNĐ, 0 nếu không phạt tiền")
    license_points: int | None = Field(default=None, description="Số điểm bị trừ trên giấy phép lái xe, nếu luật có quy định")
    license_suspension: str | None = Field(default=None, description="Tước quyền sử dụng giấy phép lái xe bao lâu, nếu có")
    other_penalties: list[str] = Field(default_factory=list, description="Hình thức phạt bổ sung / biện pháp khắc phục khác")


class SanctionOutput(BaseModel):
    violations: list[Violation] = Field(default_factory=list)
    unresolved_reason: str | None = Field(
        default=None, description="Chỉ điền khi tài liệu HOÀN TOÀN không có mức phạt cho hành vi được hỏi")


class ProcedureOutput(BaseModel):
    procedure_name: str = Field(description="Tên thủ tục")
    required_documents: list[str] = Field(default_factory=list, description="Hồ sơ, giấy tờ cần chuẩn bị")
    steps: list[str] = Field(default_factory=list, description="Các bước thực hiện theo thứ tự")
    where_to_submit: str | None = Field(default=None, description="Nơi nộp / cơ quan giải quyết")
    fees: str | None = Field(default=None, description="Lệ phí, nếu tài liệu có")
    processing_time: str | None = Field(default=None, description="Thời hạn giải quyết, nếu tài liệu có")
    legal_basis: list[str] = Field(default_factory=list, description="Điều/khoản + văn bản quy định thủ tục")
    doc_refs: list[int] = Field(default_factory=list, description="Số thứ tự [n] các tài liệu đã dùng")
    unresolved_reason: str | None = Field(default=None, description="Chỉ điền khi tài liệu không có thủ tục được hỏi")
