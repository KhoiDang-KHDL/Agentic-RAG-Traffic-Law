from __future__ import annotations

import argparse
import hashlib
import json
import time
import uuid

from qdrant_client import QdrantClient, models
from tqdm import tqdm

from ai.infrastructure.config import ROOT, settings
from ai.rag.embedding_client import get_embedder

CHUNKS_PATH = ROOT / "data-ingestion" / "chunks" / "hierarchical_chunks.jsonl"
PARENT_DICT_PATH = settings.parent_dict_file
QDRANT_URL = settings.qdrant_url
COLLECTION = settings.qdrant_collection
BATCH_SIZE = 32
TEST_QUERY = "Vượt đèn đỏ bị phạt bao nhiêu tiền?"


def point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"traffic-law/{chunk_id}"))


def text_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def load_chunks(path: Path) -> tuple[list[dict], dict[str, dict]]:
    children, parents = [], {}
    with path.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["type"] == "parent":
                parents[r["chunk_id"]] = {"full_text": r["full_text"], **r["metadata"]}
            else:
                children.append(r)
    return children, parents


def to_payload(r: dict) -> dict:
    return {"chunk_id": r["chunk_id"], "parent_id": r["parent_id"], "type": r["type"],
            "text": r["text"], "text_hash": text_hash(r["text"]), **r["metadata"]}


def ensure_collection(client: QdrantClient, dim: int, recreate: bool) -> None:
    if recreate and client.collection_exists(COLLECTION):
        client.delete_collection(COLLECTION)
        print(f"Đã xóa collection '{COLLECTION}'")
    if not client.collection_exists(COLLECTION):
        client.create_collection(
            COLLECTION,
            vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE),
        )
        for field in ("file_id", "type", "doc_scope", "parent_id"):
            client.create_payload_index(COLLECTION, field, models.PayloadSchemaType.KEYWORD)
        print(f"Đã tạo collection '{COLLECTION}' ({dim} chiều, Cosine)")


def existing_hashes(client: QdrantClient) -> dict[str, str]:
    found, offset = {}, None
    while True:
        points, offset = client.scroll(COLLECTION, limit=1000, offset=offset,
                                       with_payload=["text_hash"], with_vectors=False)
        found.update({str(p.id): p.payload.get("text_hash", "") for p in points})
        if offset is None:
            return found


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--recreate", action="store_true", help="xóa collection và nạp lại từ đầu")
    args = ap.parse_args()

    children, parents = load_chunks(CHUNKS_PATH)
    print(f"Đọc {len(children)} child, {len(parents)} parent từ {CHUNKS_PATH.relative_to(ROOT)}")

    PARENT_DICT_PATH.write_text(json.dumps(parents, ensure_ascii=False), encoding="utf-8")
    print(f"Ghi {PARENT_DICT_PATH.relative_to(ROOT)} ({len(parents)} parent)")

    t0 = time.time()
    embedder = get_embedder()
    print(f"Nạp model xong ({time.time() - t0:.0f}s): {embedder.dim} chiều, tối đa {embedder.max_tokens} token")
    client = QdrantClient(url=QDRANT_URL, timeout=60)
    ensure_collection(client, embedder.dim, args.recreate)

    wanted = {point_id(r["chunk_id"]): r for r in children}
    have = existing_hashes(client)
    todo = [r for pid, r in wanted.items() if have.get(pid) != text_hash(r["text"])]
    stale = [pid for pid in have if pid not in wanted]
    print(f"Qdrant đang có {len(have)} | cần embed {len(todo)} | cần xóa {len(stale)}")

    for i in tqdm(range(0, len(todo), BATCH_SIZE), desc="Embedding", unit="lô"):
        batch = todo[i:i + BATCH_SIZE]
        vectors = embedder.embed_documents([r["text"] for r in batch], batch_size=BATCH_SIZE)
        client.upsert(COLLECTION, points=[
            models.PointStruct(id=point_id(r["chunk_id"]), vector=v, payload=to_payload(r))
            for r, v in zip(batch, vectors)
        ])
    if stale:
        client.delete(COLLECTION, points_selector=models.PointIdsList(points=stale))

    total = client.count(COLLECTION, exact=True).count
    print(f"Xong. Collection '{COLLECTION}' có {total} point (mong đợi {len(children)})")

    over = [r["chunk_id"] for r in children if embedder.count_tokens(r["text"]) > embedder.max_tokens]
    print(f"Chunk vượt {embedder.max_tokens} token: {len(over)}/{len(children)} "
          f"({100 * len(over) / len(children):.1f}%) — ví dụ: {over[:3]}")

    print(f'\nThử tìm: "{TEST_QUERY}"')
    hits = client.query_points(COLLECTION, query=embedder.embed_query(TEST_QUERY), limit=3).points
    for h in hits:
        p = h.payload
        print(f"  {h.score:.3f}  {p['file_id']}  {p['article'][:60]}")
        print(f"         {p['text'][:140]}...")


if __name__ == "__main__":
    main()
