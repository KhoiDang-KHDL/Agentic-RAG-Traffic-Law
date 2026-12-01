# Trợ lý Luật Giao thông Đường bộ Việt Nam — Agentic RAG

Chatbot hỏi đáp về Luật Giao thông Đường bộ Việt Nam. Hệ thống tra cứu văn bản luật thật trước khi trả lời, phối hợp nhiều agent
(phân loại câu hỏi → tra cứu → phân tích hành vi / tra mức phạt / thủ tục → kiểm tra căn cứ → viết câu trả lời) và trả lời dạng stream.

> ⚠️ Câu trả lời chỉ mang tính tham khảo, không thay thế tư vấn pháp lý chính thức.

## Tính năng
- Tra mức xử phạt, mức trừ điểm giấy phép lái xe, phân tích một tình huống có vi phạm hay không, hướng dẫn thủ tục
  (giấy phép lái xe, đăng ký, đăng kiểm xe).
- Tách câu hỏi kép ("chở 3 và vượt đèn đỏ") thành nhiều câu con, viết lại sang thuật ngữ luật trước khi tìm.
- Tìm kiếm lai: BM25 + vector (Qdrant) → RRF → Cohere rerank; điểm thấp thì tìm thêm trên web (Tavily, chỉ tên miền tin cậy).
- Kiểm tra bằng code: mọi số tiền phạt phải có nguyên văn trong tài liệu, trích dẫn phải trỏ tới tài liệu có thật; sai thì agent làm lại.
- Nhớ ngữ cảnh hội thoại ("Còn ô tô thì sao?"), lưu lịch sử chat, đăng nhập JWT, giới hạn tần suất.

## Kiến trúc
```mermaid
flowchart LR
  U[Trình duyệt] -->|:3000| F[frontend<br/>React + Nginx]
  F -->|/api| B[web-backend<br/>FastAPI · JWT]
  B --> P[(PostgreSQL)]
  B --> R[(Redis)]
  B -->|SSE| A[ai-service<br/>FastAPI · LangGraph]
  A --> Q[(Qdrant)]
  A --> R
  A -->|MCP| M1[mcp-retrieval<br/>Tavily]
  A -->|MCP| M2[mcp-rerank<br/>Cohere]
```
Đồ thị agent (LangGraph):
```
orchestrator ──(chào hỏi / ngoài phạm vi)──▶ END
     └─(hỏi luật)─▶ knowledge ─┬─▶ analyst ────────┐
                               ├─▶ sanction ───────┼─▶ validator ─(đạt)─▶ synthesizer ─▶ END
                               └─▶ admin_procedure ┘       └─(lỗi)─▶ chỉ agent lỗi chạy lại
```

## Công nghệ
| Phần | Công nghệ |
|---|---|
| AI | Python 3.12, LangGraph, LangChain, Gemini (chuỗi model dự phòng), embedding `huyydangg/DEk21_hcmute_embedding` + pyvi, Qdrant, BM25, Cohere `rerank-v3.5`, Tavily, MCP (Streamable HTTP) |
| Backend | FastAPI, SQLAlchemy async + asyncpg, Alembic, PyJWT, bcrypt, Redis |
| Frontend | React 19, Vite 8, react-markdown |
| Hạ tầng | Docker Compose, Nginx, PostgreSQL 17, Redis 8, Qdrant 1.20 |

## Cấu trúc thư mục
```
ai/              AI service: agents, RAG, MCP servers, chunking + indexing
backend/         Backend gateway: auth, phiên chat, proxy SSE, Alembic, tests
frontend/        Giao diện React + cấu hình Nginx
data/processed/  33 văn bản luật dạng Markdown (nguồn: vbpl.vn)
data/metadata/   Danh sách văn bản giao thông đã lọc theo tiêu đề
scripts/         Kiểm tra hạ tầng, đánh giá tìm kiếm, client dòng lệnh
```

## Chạy toàn bộ bằng Docker
Cần: Docker Desktop (≥ 6 GB RAM cho Docker), Python 3.12 (chỉ để nạp dữ liệu lần đầu), API key Gemini, Cohere (Tavily tùy chọn).

1. Tạo file cấu hình và điền key:
   ```powershell
   Copy-Item .env.example .env
   python -c "import secrets; print(secrets.token_hex(32))"   # dán vào JWT_SECRET_KEY
   ```
   Điền `GEMINI_API_KEY`, `COHERE_API_KEY`, `TAVILY_API_KEY`, `POSTGRES_PASSWORD` (và sửa mật khẩu tương ứng trong `DATABASE_URL`).
2. Bật hạ tầng:
   ```powershell
   docker compose up -d
   ```
3. Cắt văn bản thành chunk và nạp vào Qdrant (chạy 1 lần; embedding trên CPU ~30 phút):
   ```powershell
   python -m venv .venv; .venv\Scripts\Activate.ps1
   pip install -r ai/requirements.txt
   python -m ai.util.legal_chunker
   python -m ai.util.qdrant_indexer
   ```
4. Build và chạy toàn bộ ứng dụng:
   ```powershell
   docker compose --profile app up -d --build
   docker compose --profile app ps
   ```
   Mở http://127.0.0.1:3000, đăng ký tài khoản và đặt câu hỏi. Lần đầu `ai-service` cần vài phút để tải model embedding.

Tắt: `docker compose --profile app down` (dữ liệu giữ trong volume).

## Phát triển trên máy
| Việc | Lệnh |
|---|---|
| AI service (:8001) | `uvicorn ai.main:app --port 8001` |
| MCP servers | `python -m ai.mcp.retrieval` · `python -m ai.mcp.rerank` |
| Backend (:8000) | `cd backend; pip install -r requirements-dev.txt; alembic upgrade head; uvicorn app.main:app --port 8000` |
| Frontend (:5173) | `cd frontend; npm install; npm run dev` |
| Test backend | `cd backend; pytest` |
| Test frontend | `cd frontend; npm test` |
| Hỏi thử trong terminal | `python scripts/chat_cli.py` |
| Đánh giá tìm kiếm | `python scripts/eval_retrieval.py --rewrite` |

## Giới hạn
- Gói Gemini miễn phí có hạn mức theo ngày; mỗi câu hỏi luật tốn khoảng 5–7 lượt gọi LLM.
- Dữ liệu gồm 33 văn bản; văn bản mới ban hành sau thời điểm thu thập chưa có trong kho (hệ thống tìm web khi điểm thấp, có ghi rõ nguồn web).
