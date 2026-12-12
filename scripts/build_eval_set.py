from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pydantic import BaseModel, Field

CHUNKS_FILE = ROOT / "data-ingestion" / "chunks" / "hierarchical_chunks.jsonl"
OUT_FILE = ROOT / "data" / "eval" / "retrieval_eval.jsonl"
MIN_CHARS = 200
BATCH = 10
OVERSAMPLE = 1.6

SYSTEM_PROMPT = """\
Bạn giúp xây bộ câu hỏi kiểm thử cho công cụ tìm kiếm văn bản luật giao thông đường bộ Việt Nam.
Mỗi đoạn luật bên dưới có số thứ tự [i] và một KIỂU câu hỏi cần viết. Với MỖI đoạn, viết ĐÚNG 1 câu hỏi
mà người dân có thể hỏi và đoạn đó trả lời được trực tiếp.

Quy tắc chung:
- Câu hỏi phải đủ cụ thể để đoạn này là câu trả lời đúng nhất (nêu rõ loại xe, đối tượng, hành vi… nếu đoạn có).
- KHÔNG nhắc số Điều, số Khoản, tên hay số hiệu văn bản, và KHÔNG viết "Thông tư này", "Nghị định này",
  "văn bản này" (người hỏi không biết văn bản nào). Không chép số tiền phạt hay đáp án vào câu hỏi.
- KIỂU "đời thường": lời nói hằng ngày ("xe máy", "vượt đèn đỏ", "bằng lái"…), KHÔNG chép nguyên cụm từ 4 chữ
  trở lên từ đoạn luật.
- KIỂU "luật": được dùng thuật ngữ trong văn bản luật, nhưng vẫn là câu hỏi, không chép nguyên câu.
- usable = false nếu đoạn chỉ là thủ tục hành chính nội bộ khó hỏi, hiệu lực thi hành, danh sách sửa đổi tên
  văn bản, mẫu biểu… (khi đó question để rỗng).
Trả về danh sách items, mỗi đoạn 1 item, đúng số thứ tự [i]."""


class Item(BaseModel):
    i: int = Field(description="số thứ tự [i] của đoạn luật")
    usable: bool
    question: str = ""


class Batch(BaseModel):
    items: list[Item]


def load_children() -> dict[str, list[dict]]:
    by_file: dict[str, list[dict]] = defaultdict(list)
    for line in CHUNKS_FILE.read_text(encoding="utf-8").splitlines():
        c = json.loads(line)
        if c["type"] == "child" and len(c["text"]) >= MIN_CHARS:
            by_file[c["metadata"]["file_id"]].append(c)
    return by_file


def allocate(by_file: dict[str, list[dict]], n: int) -> dict[str, int]:
    weights = {f: math.sqrt(len(cs)) for f, cs in by_file.items()}
    total = sum(weights.values())
    return {f: max(1, round(n * w / total)) for f, w in weights.items()}


def sample(by_file: dict[str, list[dict]], n: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    picked: list[dict] = []
    for f, k in sorted(allocate(by_file, n).items()):
        chunks = by_file[f][:]
        rng.shuffle(chunks)
        seen_parents: set[str] = set()
        for c in chunks:
            if c["parent_id"] in seen_parents:
                continue
            seen_parents.add(c["parent_id"])
            picked.append(c)
            if len(seen_parents) >= k:
                break
    rng.shuffle(picked)
    return picked


def longest_shared_words(question: str, text: str) -> int:
    norm = lambda s: re.findall(r"\w+", s.lower())
    q, t = norm(question), " " + " ".join(norm(text)) + " "
    best = 0
    for i in range(len(q)):
        for j in range(i + best + 1, len(q) + 1):
            if " " + " ".join(q[i:j]) + " " in t:
                best = j - i
            else:
                break
    return best


def ask_llm(llm, chunks: list[dict], styles: list[str]) -> dict[int, str]:
    parts = [f"[{i}] KIỂU: {s}\n{c['text']}" for i, (c, s) in enumerate(zip(chunks, styles))]
    result: Batch = llm.invoke([("system", SYSTEM_PROMPT), ("human", "\n\n---\n\n".join(parts))])
    return {it.i: it.question.strip() for it in result.items
            if it.usable and it.question.strip() and 0 <= it.i < len(chunks)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=150, help="số câu hỏi muốn có")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--sleep", type=float, default=4.0, help="nghỉ giữa 2 lần gọi Gemini (tránh 429)")
    args = ap.parse_args()

    from ai.infrastructure.llm_router import get_llm
    llm = get_llm("rewrite", schema=Batch)

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    done = []
    if OUT_FILE.exists():
        done = [json.loads(x) for x in OUT_FILE.read_text(encoding="utf-8").splitlines() if x.strip()]
    tried = {d["chunk_id"] for d in done}
    used_parents = {d["parent_id"] for d in done if not d.get("skipped")}
    have = sum(1 for d in done if not d.get("skipped"))
    queue = [c for c in sample(load_children(), math.ceil(args.n * OVERSAMPLE), args.seed)
             if c["chunk_id"] not in tried and c["parent_id"] not in used_parents]
    print(f"Đã có {have} câu · cần {args.n} · còn {len(queue)} chunk trong hàng chờ")

    with OUT_FILE.open("a", encoding="utf-8") as out:
        while have < args.n and queue:
            batch, queue = queue[:BATCH], queue[BATCH:]
            styles = ["đời thường" if (have + i) % 2 == 0 else "luật" for i in range(len(batch))]
            try:
                questions = ask_llm(llm, batch, styles)
            except Exception as e:
                print(f"LLM lỗi, dừng lại (chạy lại để tiếp tục): {type(e).__name__}: {str(e)[:200]}")
                break
            for i, c in enumerate(batch):
                m = c["metadata"]
                rec = {"chunk_id": c["chunk_id"], "parent_id": c["parent_id"],
                       "file_id": m["file_id"], "article_no": m.get("article_no")}
                q = questions.get(i)
                if q is None or have >= args.n:
                    if q is None:
                        out.write(json.dumps({**rec, "skipped": True}, ensure_ascii=False) + "\n")
                    continue
                have += 1
                rec = {"id": f"q{have:03d}", "question": q, "style": styles[i], **rec,
                       "article": m.get("article"), "copied_words": longest_shared_words(q, c["text"])}
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            print(f"  +{len(questions)}/{len(batch)} câu → {have}/{args.n}")
            if have < args.n and queue:
                time.sleep(args.sleep)

    print(f"Xong: {have} câu trong {OUT_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
