from __future__ import annotations

import logging

from ai.agents.state import AgentState

logger = logging.getLogger(__name__)

AGENT_OF_INTENT = {
    "BEHAVIOR_ANALYSIS": ("analyst", "legal_analysis"),
    "PENALTY_LOOKUP": ("sanction", "sanction_details"),
    "ADMIN_PROCEDURE": ("admin_procedure", "admin_procedure_details"),
}


def _bad_refs(refs: list[int], n_sources: int) -> list[int]:
    return [r for r in refs if not 1 <= r <= n_sources]


def check_analyst(out: dict) -> list[str]:
    issues = []
    n = len(out.get("sources", []))
    if not out.get("findings"):
        issues.append("Không có kết luận nào (findings rỗng) — hãy xét từng hành vi trong câu hỏi.")
    for f in out.get("findings", []):
        if f.get("verdict") == "vi_pham" and not f.get("legal_basis", "").strip():
            issues.append(f"Kết luận vi phạm cho '{f.get('behavior')}' nhưng thiếu căn cứ pháp lý (điểm/khoản/Điều).")
        if f.get("verdict") == "vi_pham" and not f.get("doc_refs"):
            issues.append(f"Kết luận vi phạm cho '{f.get('behavior')}' nhưng không ghi số tài liệu [n].")
        if bad := _bad_refs(f.get("doc_refs", []), n):
            issues.append(f"'{f.get('behavior')}' trích tài liệu không tồn tại: {bad} (chỉ có [1]..[{n}]).")
    return issues


def check_sanction(out: dict) -> list[str]:
    issues = []
    violations = out.get("violations", [])
    if not violations and not (out.get("unresolved_reason") or "").strip():
        issues.append("Không có mức phạt nào và cũng không giải thích lý do (unresolved_reason).")
    for v in violations:
        name = v.get("violation", "?")[:60]
        if not v.get("legal_basis", "").strip():
            issues.append(f"'{name}': thiếu căn cứ pháp lý.")
        if not v.get("source"):
            issues.append(f"'{name}': doc_ref={v.get('doc_ref')} không phải số tài liệu hợp lệ.")
        if v.get("fine_min", 0) > v.get("fine_max", 0):
            issues.append(f"'{name}': fine_min lớn hơn fine_max.")
        if not v.get("amount_verified"):
            lo, hi = (f"{v.get(k, 0):,}".replace(",", ".") for k in ("fine_min", "fine_max"))
            issues.append(f"'{name}': số tiền {lo}–{hi} đồng KHÔNG có nguyên văn trong "
                          f"tài liệu [{v.get('doc_ref')}] — chép đúng câu 'Phạt tiền từ ... đến ...' của khoản chứa hành vi.")
    return issues


def check_admin_procedure(out: dict) -> list[str]:
    issues = []
    has_content = out.get("required_documents") or out.get("steps")
    if not has_content and not (out.get("unresolved_reason") or "").strip():
        issues.append("Không có hồ sơ cũng không có các bước, và không giải thích lý do (unresolved_reason).")
    if has_content and not out.get("legal_basis"):
        issues.append("Có nội dung thủ tục nhưng thiếu căn cứ pháp lý.")
    if bad := _bad_refs(out.get("doc_refs", []), len(out.get("sources", []))):
        issues.append(f"Trích tài liệu không tồn tại: {bad}.")
    return issues


CHECKS = {"analyst": check_analyst, "sanction": check_sanction, "admin_procedure": check_admin_procedure}


def validator_node(state: AgentState) -> dict:
    issues: list[dict] = []
    checked: list[str] = []
    for intent in state.get("detailed_intents") or []:
        if intent not in AGENT_OF_INTENT:
            continue
        agent, field = AGENT_OF_INTENT[intent]
        checked.append(agent)
        out = state.get(field) or {}
        if not out:
            msgs = ["Agent chưa trả kết quả."]
        elif "error" in out:
            msgs = [f"Agent bị lỗi khi gọi LLM ({out['error']})."]
        else:
            msgs = CHECKS[agent](out)
        issues += [{"agent": agent, "message": m} for m in msgs]

    retry = state.get("retry_count", 0)
    report = {"is_valid": not issues, "issues": issues, "checked": checked, "attempt": retry + 1}
    if issues:
        logger.warning("Validator: %d lỗi (lần %d): %s", len(issues), retry + 1, [i["message"][:60] for i in issues])
        return {"validation_report": report, "retry_count": retry + 1}
    logger.info("Validator: đạt (%s)", checked)
    return {"validation_report": report}
