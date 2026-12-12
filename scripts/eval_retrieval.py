from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai.rag.hybrid_retrieval import RERANK_POOL, get_retriever, rrf_fuse

RESULTS_DIR = ROOT / "data" / "eval" / "results"
REWRITE_CACHE = ROOT / "data" / "eval" / "rewrite_cache.json"
KS = (1, 5, 10)
MAX_K = max(KS)

HANDMADE = [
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


def handmade_cases() -> list[dict]:
    def checker(file_id, articles, pattern):
        return lambda c: (c["file_id"] == file_id and c.get("article_no") in articles
                          and re.search(pattern, c["text"]) is not None)
    return [{"id": f"h{i:02d}", "question": q, "style": style, "hit": {"article": checker(f, arts, pat)}}
            for i, (q, style, f, arts, pat) in enumerate(HANDMADE, 1)]


def jsonl_cases(path: Path) -> list[dict]:
    cases = []
    for line in path.read_text(encoding="utf-8").splitlines():
        d = json.loads(line) if line.strip() else {}
        if not d or d.get("skipped"):
            continue
        cases.append({"id": d["id"], "question": d["question"], "style": d["style"], "gold": d["chunk_id"],
                      "hit": {"article": lambda c, p=d["parent_id"]: c.get("parent_id") == p,
                              "chunk": lambda c, cid=d["chunk_id"]: c["chunk_id"] == cid}})
    return cases


def first_hit_rank(ids: list[str], by_id: dict, hit) -> int | None:
    for rank, cid in enumerate(ids[:MAX_K], start=1):
        if hit(by_id[cid]):
            return rank
    return None


def rewrite_all(cases: list[dict]) -> None:
    from ai.tools.rewrite_query import rewrite_query
    cache = json.loads(REWRITE_CACHE.read_text(encoding="utf-8")) if REWRITE_CACHE.exists() else {}
    unchanged_streak = 0
    for i, c in enumerate(cases, 1):
        q = c["question"]
        if q not in cache:
            rw = asyncio.run(rewrite_query(q))
            if rw == q:
                unchanged_streak += 1
                if unchanged_streak >= 5:
                    REWRITE_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
                    sys.exit("5 câu liên tiếp không đổi → có lẽ Gemini hết hạn mức. Đã lưu cache, chạy lại sau.")
            else:
                unchanged_streak = 0
                cache[q] = rw
                REWRITE_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"  viết lại {i}/{len(cases)}", end="\r")
        c["original"] = q
        c["question"] = cache.get(q, q)
    print()


def summarize(rows: list[dict], methods: list[str], level: str) -> dict:
    out = {}
    for m in methods:
        ranks = [r["ranks"][m][level] for r in rows]
        out[m] = {f"R@{k}": sum(1 for x in ranks if x and x <= k) / len(ranks) for k in KS}
        out[m]["MRR"] = sum(1 / x for x in ranks if x) / len(ranks)
    return out


def print_table(title: str, table: dict, n: int) -> None:
    print(f"\n{title}  (n = {n})")
    print(f"  {'cách':<8}" + "".join(f"{k:>8}" for k in next(iter(table.values()))))
    for m, vals in table.items():
        print(f"  {m:<8}" + "".join(f"{v:>8.3f}" for v in vals.values()))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", type=Path, help="file .jsonl từ build_eval_set.py (bỏ trống = 12 câu viết tay)")
    ap.add_argument("--limit", type=int, help="chỉ chấm N câu đầu (thử nhanh)")
    ap.add_argument("--no-rerank", action="store_true")
    ap.add_argument("--sleep", type=float, default=7.0, help="nghỉ giữa 2 lần gọi Cohere (key trial ~10 lần/phút)")
    ap.add_argument("--rewrite", action="store_true", help="viết lại câu hỏi bằng rewrite_query trước khi tìm")
    args = ap.parse_args()

    cases = jsonl_cases(args.set) if args.set else handmade_cases()
    cases = cases[:args.limit] if args.limit else cases
    levels = list(cases[0]["hit"])
    if args.rewrite:
        rewrite_all(cases)

    r = get_retriever()
    methods = ["bm25", "vector", "rrf"] + ([] if args.no_rerank else ["rerank"])
    rows, rerank_failed = [], 0
    print(f"{'#':<6}{'kiểu':<11}" + "".join(f"{m:>8}" for m in methods) + "   câu hỏi   (hạng đáp án mức Điều, — = ngoài top 10)")
    for i, case in enumerate(cases, 1):
        q = case["question"]
        bm25_ids, vec_ids = r.search_bm25(q), r.search_vector(q)
        fused = rrf_fuse({"bm25": bm25_ids, "vector": vec_ids})
        rrf_ids = sorted(fused, key=fused.get, reverse=True)
        lists = {"bm25": bm25_ids, "vector": vec_ids, "rrf": rrf_ids}
        if "rerank" in methods:
            if i > 1:
                time.sleep(args.sleep)
            out = r.rerank(q, rrf_ids[:RERANK_POOL], MAX_K)
            if out is None:
                rerank_failed += 1
            lists["rerank"] = [cid for cid, _ in out] if out else rrf_ids
        ranks = {m: {lv: first_hit_rank(lists[m], r.by_id, case["hit"][lv]) for lv in levels} for m in methods}
        rows.append({"id": case["id"], "style": case["style"], "question": q, "original": case.get("original"),
                     "gold": case.get("gold"), "ranks": ranks, "top5": {m: lists[m][:5] for m in methods}})
        print(f"{case['id']:<6}{case['style']:<11}"
              + "".join(f"{ranks[m]['article'] or '—':>8}" for m in methods) + f"   {q[:55]}")

    report = {}
    for lv in levels:
        name = {"article": "mức Điều (đúng Điều)", "chunk": "mức Khoản (đúng đoạn)"}[lv]
        report[lv] = {"all": summarize(rows, methods, lv)}
        print_table(f"== {name} · tất cả", report[lv]["all"], len(rows))
        for style in sorted({x["style"] for x in rows}):
            sub = [x for x in rows if x["style"] == style]
            report[lv][style] = summarize(sub, methods, lv)
            print_table(f"   {name} · {style}", report[lv][style], len(sub))
    if rerank_failed:
        print(f"\nCẢNH BÁO: Cohere lỗi {rerank_failed}/{len(rows)} lần → cột rerank của các câu đó là RRF.")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = RESULTS_DIR / f"{args.set.stem if args.set else 'handmade'}{'_rewrite' if args.rewrite else ''}.json"
    out_file.write_text(json.dumps({"n": len(rows), "methods": methods, "rerank_failed": rerank_failed,
                                    "report": report, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nĐã lưu {out_file.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
