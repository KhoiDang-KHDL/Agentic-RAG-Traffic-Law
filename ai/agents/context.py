from __future__ import annotations

import re

from ai.rag.hybrid_retrieval import get_retriever

MAX_CLAUSE_CHARS = 6000
MAX_TOTAL_CHARS = 40000
_PREFIX = re.compile(r"^\[[^\]]*\]\s*")


def _strip_prefix(text: str) -> str:
    return _PREFIX.sub("", text, count=1)


def _join_without_overlap(a: str, b: str, max_overlap: int = 300) -> str:
    for n in range(min(max_overlap, len(a), len(b)), 20, -1):
        if a.endswith(b[:n]):
            return a + b[n:]
    return a + "\n" + b


def full_clause_text(doc: dict) -> str:
    if doc.get("origin") != "local" or not doc.get("clause_no"):
        return _strip_prefix(doc.get("text", ""))
    siblings = sorted(
        (c for c in get_retriever().chunks
         if c.get("parent_id") == doc.get("parent_id") and c.get("clause_no") == doc["clause_no"]),
        key=lambda c: c["chunk_id"])
    if len(siblings) <= 1:
        return _strip_prefix(doc["text"])
    text = _strip_prefix(siblings[0]["text"])
    for s in siblings[1:]:
        text = _join_without_overlap(text, _strip_prefix(s["text"]))
    return text[:MAX_CLAUSE_CHARS]


_SUPPLEMENT = re.compile(r"^\d+\.\s*Ngoài việc bị áp dụng")


def supplementary_clauses(parent_id: str) -> list[dict]:
    firsts: dict[int, dict] = {}
    for c in get_retriever().chunks:
        if c.get("parent_id") == parent_id and c.get("clause_no"):
            if c["clause_no"] not in firsts or c["chunk_id"] < firsts[c["clause_no"]]["chunk_id"]:
                firsts[c["clause_no"]] = c
    out = []
    for no, c in sorted(firsts.items()):
        if _SUPPLEMENT.match(_strip_prefix(c["text"])):
            label = f"Điều {c.get('article_no', '')} khoản {no} — {c.get('file_name', '')}"
            out.append({**c, "origin": "local", "citation": label, "supplement": True})
    return out


def format_docs(docs: list[dict], sub_queries: list[str]) -> tuple[str, list[dict]]:
    parents = list(dict.fromkeys(d["parent_id"] for d in docs if d.get("origin") == "local" and d.get("clause_no")))
    docs = list(docs) + [s for p in parents for s in supplementary_clauses(p)]
    blocks, numbered, seen, total = [], [], set(), 0
    for d in docs:
        key = (d.get("parent_id"), d.get("clause_no")) if d.get("clause_no") else d.get("chunk_id") or d.get("url")
        if key in seen:
            continue
        seen.add(key)
        body = full_clause_text(d)
        if total + len(body) > MAX_TOTAL_CHARS:
            break
        total += len(body)
        numbered.append(d)
        n = len(numbered)
        if d.get("supplement"):
            note = "khoản phạt bổ sung / trừ điểm của cùng Điều, kèm theo tự động"
        else:
            src = "WEB — chỉ tham khảo, có thể đã cũ" if d.get("origin") == "web" else "văn bản luật trong kho"
            q = sub_queries[d.get("sub_query_idx", 0)] if d.get("sub_query_idx", 0) < len(sub_queries) else ""
            note = f"nguồn: {src}; tìm cho câu hỏi: {q}"
        title = f"\nTên điều: {d['article'][:250]}" if d.get("origin") == "local" and d.get("article") else ""
        blocks.append(f"[{n}] {d.get('citation', '')}{title}\n({note})\n{body}")
    return ("\n\n".join(blocks) if blocks else "(không tìm được tài liệu nào)"), numbered


def retry_feedback(state: dict, agent: str) -> str:
    issues = [i for i in (state.get("validation_report") or {}).get("issues", []) if i.get("agent") == agent]
    if not issues:
        return ""
    return "LẦN TRƯỚC BẠN MẮC CÁC LỖI SAU, HÃY SỬA:\n" + "\n".join(f"- {i['message']}" for i in issues)
