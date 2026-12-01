from conftest import parse_sse, register_and_login


async def test_chat_json_creates_session_and_saves_both_messages(client, fake_ai):
    h = await register_and_login(client)
    r = await client.post("/api/v1/chat", json={"query": "Xe máy vượt đèn đỏ phạt bao nhiêu?"}, headers=h)
    assert r.status_code == 200, r.text
    data = r.json()
    sid = data["session_id"]
    assert data["assistant_message"]["content"] == "Trả lời cho: Xe máy vượt đèn đỏ phạt bao nhiêu?"
    assert data["assistant_message"]["meta"]["sources"][0]["citation"].startswith("Điều 7")
    assert fake_ai.calls[-1][2] == {"query": "Xe máy vượt đèn đỏ phạt bao nhiêu?", "session_id": sid}

    sessions = (await client.get("/api/v1/sessions", headers=h)).json()
    assert [s["title"] for s in sessions] == ["Xe máy vượt đèn đỏ phạt bao nhiêu?"]
    detail = (await client.get(f"/api/v1/sessions/{sid}", headers=h)).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]

    await client.post("/api/v1/chat", json={"query": "Còn ô tô thì sao?", "session_id": sid}, headers=h)
    detail = (await client.get(f"/api/v1/sessions/{sid}", headers=h)).json()
    assert [m["content"][:9] for m in detail["messages"]] == ["Xe máy vư", "Trả lời c", "Còn ô tô ", "Trả lời c"]
    assert len((await client.get("/api/v1/sessions", headers=h)).json()) == 1


async def test_chat_stream_forwards_events_and_saves(client):
    h = await register_and_login(client)
    r = await client.post("/api/v1/chat/stream", json={"query": "Vượt đèn đỏ"}, headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert ": ping" in r.text
    events = parse_sse(r.text)
    assert [e for e, _ in events] == ["session", "step", "token", "token", "done"]
    assert "".join(d["text"] for e, d in events if e == "token") == "Trả lời cho: Vượt đèn đỏ"
    sid = events[0][1]["session_id"]
    assert events[-1][1]["assistant_message"]["content"] == "Trả lời cho: Vượt đèn đỏ"
    detail = (await client.get(f"/api/v1/sessions/{sid}", headers=h)).json()
    assert len(detail["messages"]) == 2


async def test_ai_failures_save_nothing(client, fake_ai):
    h = await register_and_login(client)
    sid = (await client.post("/api/v1/sessions", json={}, headers=h)).json()["id"]

    fake_ai.mode = "error_event"
    events = parse_sse((await client.post("/api/v1/chat/stream", json={"query": "a", "session_id": sid},
                                          headers=h)).text)
    assert events[-1][0] == "error"

    fake_ai.mode = "down"
    r = await client.post("/api/v1/chat", json={"query": "a", "session_id": sid}, headers=h)
    assert r.status_code == 503 and "không khả dụng" in r.json()["detail"]
    events = parse_sse((await client.post("/api/v1/chat/stream", json={"query": "a", "session_id": sid},
                                          headers=h)).text)
    assert events[-1] == ("error", {"message": "AI service hiện không khả dụng, vui lòng thử lại sau."})

    detail = (await client.get(f"/api/v1/sessions/{sid}", headers=h)).json()
    assert detail["messages"] == []


async def test_cannot_touch_other_users_session(client):
    h_an = await register_and_login(client, "an@example.com")
    h_binh = await register_and_login(client, "binh@example.com")
    sid = (await client.post("/api/v1/sessions", json={"title": "Của An"}, headers=h_an)).json()["id"]
    assert (await client.get(f"/api/v1/sessions/{sid}", headers=h_binh)).status_code == 404
    assert (await client.delete(f"/api/v1/sessions/{sid}", headers=h_binh)).status_code == 404
    r = await client.post("/api/v1/chat", json={"query": "x", "session_id": sid}, headers=h_binh)
    assert r.status_code == 404
    assert (await client.get("/api/v1/sessions", headers=h_binh)).json() == []


async def test_rename_and_delete_session(client, fake_ai):
    h = await register_and_login(client)
    sid = (await client.post("/api/v1/chat", json={"query": "abc"}, headers=h)).json()["session_id"]
    r = await client.patch(f"/api/v1/sessions/{sid}", json={"title": "Tên mới"}, headers=h)
    assert r.status_code == 200 and r.json()["title"] == "Tên mới"
    assert (await client.delete(f"/api/v1/sessions/{sid}", headers=h)).status_code == 204
    assert ("DELETE", f"/api/v1/sessions/{sid}", None) in fake_ai.calls
    assert (await client.get(f"/api/v1/sessions/{sid}", headers=h)).status_code == 404


async def test_chat_rate_limit(client):
    h = await register_and_login(client)
    codes = [(await client.post("/api/v1/chat", json={"query": "x"}, headers=h)).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
    r = await client.post("/api/v1/chat", json={"query": "x"}, headers=h)
    assert r.status_code == 429 and 1 <= int(r.headers["Retry-After"]) <= 60
    h2 = await register_and_login(client, "binh@example.com")
    assert (await client.post("/api/v1/chat", json={"query": "x"}, headers=h2)).status_code == 200


async def test_make_title():
    from app.api.chat import make_title
    assert make_title("  Xe   máy  ") == "Xe máy"
    long = "Người điều khiển xe mô tô chở theo hai người trên đường cao tốc vào ban đêm thì bị phạt thế nào"
    t = make_title(long)
    assert len(t) <= 61 and t.endswith("…") and long.startswith(t[:-1])
