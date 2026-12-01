from __future__ import annotations

import argparse
import getpass
import json
import sys
import time

import httpx

if sys.platform.startswith("win"):
    sys.stdout.reconfigure(encoding="utf-8")


def read_sse(response: httpx.Response):
    event, data = "message", []
    for line in response.iter_lines():
        if line == "":
            if data:
                yield event, json.loads("\n".join(data))
            event, data = "message", []
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())


def login(api: httpx.Client, email: str, password: str) -> None:
    r = api.post("/auth/login", json={"email": email, "password": password})
    if r.status_code == 401:
        reg = api.post("/auth/register", json={"email": email, "password": password})
        if reg.status_code != 201:
            sys.exit(f"Không đăng nhập/đăng ký được: {r.status_code} {r.text} | {reg.status_code} {reg.text}")
        print(f"Đã đăng ký tài khoản mới {email}")
        r = api.post("/auth/login", json={"email": email, "password": password})
    r.raise_for_status()
    api.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    print("Đăng nhập OK →", api.get("/auth/me").json()["email"])


def ask(api: httpx.Client, query: str, session_id: str | None) -> str | None:
    print(f"\n### Bạn: {query}")
    t0 = time.time()
    got_token = False
    body = {"query": query, **({"session_id": session_id} if session_id else {})}
    with api.stream("POST", "/chat/stream", json=body, timeout=300) as r:
        if r.status_code != 200:
            print(f"Lỗi HTTP {r.status_code}: {r.read().decode('utf-8', 'replace')}")
            return session_id
        for event, data in read_sse(r):
            if event == "session":
                session_id = data["session_id"]
            elif event == "step" and not got_token:
                print(f"  · {data['label']} ({time.time() - t0:.1f}s)")
            elif event == "token":
                got_token = True
                print(data["text"], end="", flush=True)
            elif event == "replace":
                print("\n[thay toàn bộ]\n" + data["text"])
            elif event == "error":
                print(f"\n[LỖI] {data['message']}")
            elif event == "done":
                meta = data["assistant_message"]["meta"] or {}
                print(f"\n--- {time.time() - t0:.1f}s | phiên {session_id} | câu con: {meta.get('sub_queries')} "
                      f"| validator: {meta.get('validation_passed')}")
    return session_id


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("questions", nargs="*")
    ap.add_argument("--url", default="http://127.0.0.1:8000/api/v1")
    ap.add_argument("--email", default="demo@example.com")
    ap.add_argument("--password", default=None, help="bỏ trống → hỏi khi chạy (không hiện ra màn hình)")
    args = ap.parse_args()
    questions = args.questions or ["Xe máy vượt đèn đỏ bị phạt bao nhiêu?", "Còn ô tô thì sao?"]

    with httpx.Client(base_url=args.url, timeout=30) as api:
        login(api, args.email, args.password or getpass.getpass(f"Mật khẩu cho {args.email}: "))
        sid = None
        for q in questions:
            sid = ask(api, q, sid)
        detail = api.get(f"/sessions/{sid}").json()
        print(f"\n### Lịch sử lưu trong Postgres — phiên \"{detail['title']}\": {len(detail['messages'])} tin nhắn")
        for m in detail["messages"]:
            print(f"  [{m['created_at'][11:19]}] {m['role']:9} {m['content'][:70]!r}")
