from __future__ import annotations

import argparse
import json
import sys
import time

import httpx

if sys.platform.startswith("win"):
    sys.stdout.reconfigure(encoding="utf-8")


def read_sse(response: httpx.Response):
    event, data_lines = "message", []
    for line in response.iter_lines():
        if line == "":
            if data_lines:
                yield event, json.loads("\n".join(data_lines))
            event, data_lines = "message", []
        elif line.startswith(":"):
            continue
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())


def ask(base_url: str, query: str, session_id: str | None, show_steps: bool) -> str | None:
    body = {"query": query, **({"session_id": session_id} if session_id else {})}
    t0 = time.time()
    first_token = None
    with httpx.stream("POST", f"{base_url}/api/v1/chat/stream", json=body, timeout=300) as r:
        if r.status_code != 200:
            print(f"Lỗi HTTP {r.status_code}: {r.read().decode('utf-8', 'replace')}")
            return session_id
        for event, data in read_sse(r):
            if event == "session":
                session_id = data["session_id"]
            elif event == "step" and show_steps and first_token is None:
                print(f"  · {data['label']} ({time.time() - t0:.1f}s)", flush=True)
            elif event == "token":
                if first_token is None:
                    first_token = time.time() - t0
                    print()
                print(data["text"], end="", flush=True)
            elif event == "replace":
                print("\n\n[câu trả lời được thay toàn bộ]\n" + data["text"])
            elif event == "error":
                print(f"\n[LỖI] {data['message']}")
            elif event == "done":
                print(f"\n\n--- phiên {data['session_id']} | {data['elapsed_seconds']}s "
                      f"(chữ đầu tiên sau {first_token or 0:.1f}s) | intent {data['primary_intent']} "
                      f"{data['detailed_intents']} | {len(data['sources'])} nguồn | "
                      f"validator: {data['validation_passed']}")
                for q in data["sub_queries"]:
                    print(f"    câu con: {q}")
    return session_id


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="*")
    ap.add_argument("--url", default="http://127.0.0.1:8001")
    ap.add_argument("--session", default=None)
    ap.add_argument("--quiet", action="store_true", help="không in các bước agent")
    args = ap.parse_args()

    sid = args.session
    if args.question:
        ask(args.url, " ".join(args.question), sid, not args.quiet)
    else:
        while (q := input("\nBạn: ").strip()):
            sid = ask(args.url, q, sid, not args.quiet)
