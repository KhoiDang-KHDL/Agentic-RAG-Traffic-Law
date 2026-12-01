import argparse
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai.rag.hybrid_retrieval import RERANK_POOL, get_retriever, rrf_fuse

CASES = [
    ("Vượt đèn đỏ bị phạt bao nhiêu tiền?", "đời thường", "173920.md", {"6", "7"}, r"đèn tín hiệu"),
    ("Xe máy không chấp hành hiệu lệnh của đèn tín hiệu giao thông bị phạt bao nhiêu",
     "luật", "173920.md", {"7"}, r"đèn tín hiệu"),
    ("Uống rượu bia lái ô tô bị phạt thế nào", "đời thường", "173920.md", {"6"}, r"nồng độ cồn"),
    ("Đi xe máy mà nồng độ cồn vượt quá 80 miligam/100 mililít máu bị phạt bao nhiêu",
     "luật", "173920.md", {"7"}, r"80 miligam"),
    ("Không đội mũ bảo hiểm khi đi xe máy bị phạt bao nhiêu", "đời thường", "173920.md", {"7"}, r"mũ bảo hiểm"),
    ("Vừa lái ô tô vừa cầm điện thoại thì bị phạt không", "đời thường", "173920.md", {"6"},
     r"sử dụng điện thoại"),
    ("Ô tô chạy quá tốc độ 25 km/h bị phạt bao nhiêu", "đời thường", "173920.md", {"6"},
     r"trên 20 km/h đến 35 km/h"),
    ("Tốc độ tối đa cho phép trên đường cao tốc là bao nhiêu", "luật", "173068.md", {"9"}, r"120 km/h"),
    ("Hồ sơ đổi giấy phép lái xe gồm những gì", "luật", "175618.md", {"21"}, r"Hồ sơ"),
    ("Bao nhiêu tuổi thì được lái xe máy", "đời thường", "170620.md", {"59"}, r"tuổi"),
    ("Bằng lái bị trừ hết điểm thì phải làm sao", "đời thường", "170620.md", {"58"}, r"trừ hết điểm"),
    ("Giấy phép lái xe hạng B có thời hạn bao lâu", "luật", "170620.md", {"57"}, r"[Tt]hời hạn"),
]
TOP_K = 5


def is_hit(chunk: dict, file_id: str, articles: set[str], pattern: str) -> bool:
    return (chunk["file_id"] == file_id and chunk.get("article_no") in articles
            and re.search(pattern, chunk["text"]) is not None)


def first_hit_rank(ids: list[str], by_id: dict, case) -> int | None:
    _, _, file_id, articles, pattern = case
    for rank, cid in enumerate(ids[:TOP_K], start=1):
        if is_hit(by_id[cid], file_id, articles, pattern):
            return rank
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-rerank", action="store_true")
    ap.add_argument("--sleep", type=float, default=7.0, help="nghỉ giữa 2 lần gọi Cohere (key trial ~10 lần/phút)")
    ap.add_argument("--rewrite", action="store_true",
                    help="viết lại câu hỏi bằng rewrite_query trước khi tìm — tốn 12 lần gọi Gemini")
    args = ap.parse_args()

    r = get_retriever()
    if args.rewrite:
        import asyncio
        from ai.tools.rewrite_query import rewrite_query
        global CASES
        rewritten = [asyncio.run(rewrite_query(c[0])) for c in CASES]
        for c, rw in zip(CASES, rewritten):
            print(f"  {c[0][:50]:<52} → {rw[:90]}")
        print()
        CASES = [(rw, *c[1:]) for c, rw in zip(CASES, rewritten)]
    methods = ["bm25", "vector", "rrf"] + ([] if args.no_rerank else ["rerank"])
    ranks: dict[str, list] = {m: [] for m in methods}

    print(f"{'#':<3}{'kiểu':<11}" + "".join(f"{m:>8}" for m in methods) + "   câu hỏi")
    for i, case in enumerate(CASES, 1):
        q = case[0]
        bm25_ids, vec_ids = r.search_bm25(q), r.search_vector(q)
        fused = rrf_fuse({"bm25": bm25_ids, "vector": vec_ids})
        rrf_ids = sorted(fused, key=fused.get, reverse=True)
        lists = {"bm25": bm25_ids, "vector": vec_ids, "rrf": rrf_ids}
        if "rerank" in methods:
            if i > 1:
                time.sleep(args.sleep)
            out = r.rerank(q, rrf_ids[:RERANK_POOL], TOP_K)
            lists["rerank"] = [cid for cid, _ in out] if out else rrf_ids
        row = []
        for m in methods:
            rank = first_hit_rank(lists[m], r.by_id, case)
            ranks[m].append(rank)
            row.append(f"{rank if rank else '—':>8}")
        print(f"{i:<3}{case[1]:<11}" + "".join(row) + f"   {q[:55]}")

    print("\nhit@5 = số câu có đáp án trong top 5 · MRR = trung bình 1/hạng (1.0 = luôn đứng đầu)")
    for m in methods:
        hits = [x for x in ranks[m] if x]
        mrr = sum(1 / x for x in hits) / len(CASES)
        print(f"  {m:<7} hit@5 = {len(hits):>2}/{len(CASES)}   MRR = {mrr:.2f}")


if __name__ == "__main__":
    main()
