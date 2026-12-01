# 🚦 Agentic RAG Traffic Law Assistant (Vietnam)

[![CI](https://github.com/KhoiDang-KHDL/Agentic-RAG-Traffic-Law/actions/workflows/ci.yml/badge.svg)](https://github.com/KhoiDang-KHDL/Agentic-RAG-Traffic-Law/actions/workflows/ci.yml)

**An End-to-End Agentic AI system engineered to decompose and resolve complex, compound traffic law queries in Vietnam. Built with LangGraph for parallel multi-agent orchestration, Model Context Protocol (MCP) for modular tool serving, a hybrid search + web fallback retrieval pipeline, and a code-based validator that verifies every fine amount against the source law before answering.**

> ⚠️ Answers are for reference only and do not replace official legal advice.

---

## 📷 Demo

### Login Screen
![Login](img/login.png)

### Chat Interface - Query Input
![Chat Query](img/chat1.png)

### Chat Interface - Response
![Chat Response](img/chat2.png)

---

## 🏗️ Architecture Overview

The system is designed as a microservices architecture, dockerized for ease of development and deployment. Only the frontend (Nginx) is exposed; every other service talks over the internal Docker network.

### System Microservices
```mermaid
graph TD
    User([User]) <--> Frontend[React Frontend - Vite/Nginx]
    Frontend <--> WebBackend[FastAPI Web Backend - Gateway]
    WebBackend <--> Postgres[(PostgreSQL - Users & Chat History)]
    WebBackend <--> RedisCache[(Redis - Rate Limiting & Short-term Memory)]
    WebBackend <--> AIService[FastAPI AI Service - LangGraph]

    AIService <--> RedisCache
    AIService <--> Qdrant[(Qdrant - Vector DB)]
    AIService <--> MCPRetrieval[MCP Retrieval Server - Tavily Web Search]
    AIService <--> MCPRerank[MCP Rerank Server - Cohere Rerank]
```

| Service | Port | Role |
| :--- | :--- | :--- |
| `frontend` | `127.0.0.1:3000` | React app served by Nginx, proxies `/api` to the backend (SSE buffering disabled) |
| `web-backend` | `8000` (internal) | JWT auth, chat sessions in PostgreSQL, rate limiting, SSE proxy to the AI service |
| `ai-service` | `8001` (internal) | LangGraph agents, hybrid retrieval, conversation memory |
| `mcp-retrieval` | `8100` (internal) | MCP server wrapping Tavily web search |
| `mcp-rerank` | `8200` (internal) | MCP server wrapping Cohere Rerank |
| `postgres-db` / `redis-cache` / `qdrant-server` | `5432` / `6379` / `6333` | Storage (bound to `127.0.0.1` for local development) |

### Agentic Workflow (LangGraph StateGraph)
The AI service orchestrates multiple specialized agents using a state machine layout, guaranteeing reliable intent routing, compound query handling, and quality control:

```mermaid
flowchart TD
    Start([🚀 START])
    Orchestrator["<b>1. Orchestrator</b><br/>Intent Classification<br/>& Query Decomposition"]
    Knowledge["<b>2. Knowledge Node</b><br/>Rewrite + Hybrid Search<br/><i>all sub-queries concurrently</i>"]

    GenChat{{"GENERAL_CHAT /<br/>OUT_OF_SCOPE"}}
    Legal{{"LEGAL_CHAT"}}

    RouteGate{{"Route by<br/>detailed intents"}}

    Analyst["<b>3. Analyst Agent</b><br/>Behavior Analysis"]
    Sanction["<b>4. Sanction Agent</b><br/>Penalty & License Points"]
    Admin["<b>5. Admin Agent</b><br/>Procedure & Documents"]

    Validator["<b>6. Validator Node</b><br/>Quality Gate<br/><i>Code-based Checks</i>"]

    LoopCorrection{{"Valid?"}}

    Synthesizer["<b>7. Synthesizer</b><br/>Streamed Final Response"]
    End([✅ END])

    Start --> Orchestrator
    Orchestrator --> GenChat
    Orchestrator --> Legal

    GenChat -->|Canned Response| End
    Legal --> Knowledge

    Knowledge --> RouteGate

    RouteGate -->|Parallel| Analyst
    RouteGate -->|Parallel| Sanction
    RouteGate -->|Parallel| Admin

    Analyst --> Validator
    Sanction --> Validator
    Admin --> Validator

    Validator --> LoopCorrection

    LoopCorrection -->|✓ Valid| Synthesizer
    LoopCorrection -->|✗ Invalid, retries left<br/>re-run ONLY failed agents| Analyst
    LoopCorrection -->|✗ Invalid, retries left| Sanction
    LoopCorrection -->|✗ Invalid, retries left| Admin

    LoopCorrection -->|Max Retries| Synthesizer

    Synthesizer --> End

    classDef startEnd fill:#10b981,stroke:#059669,stroke-width:2px,color:#fff,font-weight:bold
    classDef process fill:#3b82f6,stroke:#1e40af,stroke-width:2px,color:#fff
    classDef decision fill:#f59e0b,stroke:#d97706,stroke-width:2px,color:#000,font-weight:bold
    classDef validator fill:#8b5cf6,stroke:#6d28d9,stroke-width:2px,color:#fff,font-weight:bold
    classDef synthesizer fill:#06b6d4,stroke:#0891b2,stroke-width:2px,color:#fff,font-weight:bold

    class Start,End startEnd
    class Orchestrator,Knowledge,Analyst,Sanction,Admin process
    class GenChat,Legal,RouteGate,LoopCorrection decision
    class Validator validator
    class Synthesizer synthesizer
```

## 🌟 Core AI Engineering Features

### 1. Hierarchical Markdown Chunking & Context Re-assembly
Vietnamese legal documents have strict structures: Chapter (Chương) -> Section (Mục) -> Article (Điều) -> Clause (Khoản) -> Item (Điểm).

* **Hierarchical Segmentation:** A custom [legal_chunker.py](ai/util/legal_chunker.py) state machine parses 33 Markdown legal documents into **Parent Chunks** (Articles - "Điều"), **Child Chunks** (Clauses - "Khoản") and **Appendix** chunks — 5,023 chunks in total (835 parent · 3,937 child · 245 appendix · 6 unstructured). Text is Unicode NFC-normalized, and headings written as `# Điều`, `- Điều`, `**Điều**` are all recognized.
* **Embedding-aware Sizing:** The embedding model only reads 256 tokens, so any clause longer than 1,000 characters is split into ~800-character parts with overlap. Only 1.1% of indexed chunks exceed the model limit.
* **Metadata Context Injection:** Each child chunk is prefixed with its parent article title before embedding, so the vector "knows" which vehicle type the clause belongs to:
  ```text
  [Điều 7: Xử phạt, trừ điểm giấy phép lái của người điều khiển xe mô tô, xe gắn máy, ...] 7. Phạt tiền từ 4.000.000 đồng đến 6.000.000 đồng đối với người điều khiển xe thực hiện một trong các hành vi vi phạm sau đây: ...
  ```
* **Context Re-assembly at Answer Time:** Search runs on small child chunks, but the agents receive the **complete clause** (all parts of a split clause are stitched back together), the **article title**, and the article's **supplementary clauses** (license-point deductions, license suspension). This lets the system answer "how many points are deducted?" even when only the fine clause was retrieved.

```
Nghị định 168/2024/NĐ-CP (Markdown)
 └── [Parent] Điều 7: Xử phạt, trừ điểm ... xe mô tô, xe gắn máy
      ├── [Child] Khoản 7 (Phạt tiền từ 4.000.000 đồng đến 6.000.000 đồng ...)
      │    └── [Title-prefixed chunk] -> Embedded into Qdrant
      ├── [Child] Khoản 2, phần 1/3 ... phần 3/3    (long clause split for the 256-token limit)
      └── [Child] Khoản 13 (trừ điểm giấy phép lái xe ...) -> auto-attached as supplementary context
```

### 2. Hybrid Retrieval Pipeline
Combines multiple retrieval strategies to maximize relevance and coverage:
* **Legal Query Rewriting:** Everyday wording is rewritten into legal terminology before searching (e.g. *"vượt đèn đỏ"* -> *"không chấp hành hiệu lệnh của đèn tín hiệu giao thông"*, *"xe máy"* -> *"xe mô tô, xe gắn máy"*). On a 12-question evaluation set this raised reranked hit@5 from 9/12 to **12/12** and MRR from 0.67 to **0.88**.
* **Dense Vector Search:** [Qdrant](https://qdrant.tech/) with the Vietnamese embedding model `huyydangg/DEk21_hcmute_embedding` (768-dim, cosine). Both chunks and queries are word-segmented with `pyvi`, as the PhoBERT-based model expects.
* **Lexical Keyword Search:** BM25 over lower-cased, punctuation-stripped text with word bigrams, to catch exact legal terms that pure semantic search misses.
* **Hybrid Fusion:** [hybrid_retrieval.py](ai/rag/hybrid_retrieval.py) takes the top 30 candidates from each branch and merges them with **Reciprocal Rank Fusion** (k = 60) — no score normalization needed.
* **Cross-Encoder Reranking:** The top 30 fused candidates are re-scored by [Cohere Rerank API](https://cohere.com/) (`rerank-v3.5`) and the top 5 are kept. If reranking fails, the pipeline falls back to the RRF order instead of returning nothing.
* **Adaptive Retrieval Thresholding:** If the best reranked score falls below a single configurable threshold (`SCORE_THRESHOLD = 0.4`), the system triggers the web search fallback.

### 3. Model Context Protocol (MCP) Integration
Decouples external operations into standalone **MCP Servers** (MCP SDK 2.x, Streamable HTTP transport at `/mcp`):
* **MCP Retrieval Server:** Wraps the [Tavily](https://tavily.com/) search API. One `basic` search per fallback (1 credit) restricted to trusted domains (`vbpl.vn`, `chinhphu.vn`, `thuvienphapluat.vn`, `luatvietnam.vn`), using Tavily's pre-extracted content snippets — no separate page scraping. The API key lives only in the server's environment, never in a URL.
* **MCP Rerank Server:** Leverages Cohere Rerank API (`rerank-v3.5`) to reorder web results before they reach the agents.
* **Graceful Degradation:** Missing keys, exhausted credits, rate limits or a stopped MCP server simply skip the web step — the answer is still produced from the local knowledge base.

### 4. Intelligent Query Decomposition & Smart Web Fallback
* **Query Decomposition:** When a compound query is processed (e.g., *"Xe máy chở 3 và vượt đèn đỏ bị phạt bao nhiêu?"*), the Orchestrator splits it into discrete sub-queries (sub-query 1: motorbike carrying 3 people; sub-query 2: motorbike running a red light), keeping the user's own wording. Follow-ups such as *"Còn ô tô thì sao?"* are resolved into standalone questions using the conversation memory.
* **Concurrent Retrieval:** The Knowledge node rewrites and searches all sub-queries **concurrently**; one failing sub-query does not break the others. Results are merged by a custom reducer that keeps the top-K documents **per sub-query** and de-duplicates them.
* **Score Gatekeeper:** If the post-rerank score of a sub-query drops below `0.4`, the Web Fallback server is called. Web documents are tagged `origin="web"` with their source URL, so agents prefer the local law corpus and the final answer states clearly what came from the web.

### 5. Self-Correction & Quality Control (Validator Gate)
A dedicated **Validator Node** performs **zero-latency, code-based quality checks** (no LLM calls) on agent outputs before synthesis.

**Validation Strategy:**
* **Intent-Specific Checks:**
  - **BEHAVIOR_ANALYSIS:** At least one finding per question; every "violation" verdict must cite a legal basis and numbered source documents `[n]`, and every cited `[n]` must actually exist.
  - **PENALTY_LOOKUP:** Each penalty needs a legal basis and a valid source `[n]`, `fine_min ≤ fine_max`, and the amount must appear **verbatim in the cited source text** (`amount_verified`) — a hallucinated amount is rejected even if it looks plausible. No penalty at all is only accepted with an `unresolved_reason`.
  - **ADMIN_PROCEDURE:** Requires required documents **or** steps (a "what documents do I need?" question has no steps and is still valid), a legal basis, and only existing source references.

* **Targeted Retries:**
  - Only the agents that failed are re-run (in parallel), each receiving the validator's feedback for its own output.
  - Each failure increments `retry_count`; after `AGENT_MAX_RETRIES` (default 1, to protect free-tier LLM quotas) the graph proceeds to the **Synthesizer**, which appends a code-generated warning instead of blocking indefinitely.

### 6. Streaming, Memory & Production Hardening
* **Per-request Token Streaming:** Tokens come from `graph.astream(stream_mode=["updates", "messages", "values"])` filtered to the synthesizer node — no global queue, so concurrent users never get mixed output. The UI also receives a `step` event as each agent finishes.
* **Conversation Memory:** Redis keeps the last messages of each session verbatim and summarizes older turns with an LLM; if Redis is down, answers still work (without context).
* **Gateway Guarantees:** The question and the answer are stored in PostgreSQL in **one transaction, only after the AI finished** — no orphaned questions. JWT access/refresh tokens with rotation, bcrypt password hashing, per-user and per-IP rate limiting in Redis, and real client IPs taken from Nginx-overwritten `X-Forwarded-For` headers.
* **LLM Router with Fallbacks:** Each agent role picks its model from configuration; on 429/503/timeouts the router falls through a chain of free-tier Gemini models (`gemini-3.5-flash-lite` -> `gemini-3.1-flash-lite` -> ... -> `gemini-2.5-flash`).

---

## 🛠️ Tech Stack & State Design

### Technical Stack
| Layer | Technologies | Key Role |
| :--- | :--- | :--- |
| **Web Gateway** | FastAPI, Uvicorn, PostgreSQL, SQLAlchemy 2 (asyncpg), Alembic, Redis, PyJWT, bcrypt | User auth, rate limiting, conversation storage, SSE proxy and DB migrations. |
| **Agent Orchestration** | LangGraph, LangChain Core | Multi-agent state, conditional routing, parallel fan-out (`Send`), targeted retry loops. |
| **LLMs** | Google Gemini (structured output via Pydantic schemas), DeepSeek (optional) | Intent classification, query rewriting, analysis, penalty extraction and synthesis. |
| **Embeddings & Vector DB** | `huyydangg/DEk21_hcmute_embedding` + pyvi, Qdrant, BM25 | Hybrid storage for semantic and lexical search. |
| **Reranking** | Cohere Rerank API (`rerank-v3.5`) | Cross-encoder matching for highly relevant law context retrieval. |
| **External Tools** | MCP SDK 2.x (Streamable HTTP), Tavily Search | Model Context Protocol servers for web search fallback and reranking. |
| **Frontend** | React 19, Vite 8, react-markdown + remark-gfm, Nginx | Chat UI with streamed answers, penalty tables and source citations. |
| **DevOps** | Docker, Docker Compose (profiles, healthchecks), GitHub Actions CI | Containerization, environment replication, automated tests and image builds on every push. |

### LangGraph State Design (`AgentState`)
The global state acts as the single source of truth; custom reducers merge results from parallel branches:

```python
class AgentState(TypedDict, total=False):
    # --- Client input & memory
    user_query: str
    session_id: str
    conversation_history: list[BaseMessage]   # recent turns (Redis)
    conversation_summary: str                  # LLM summary of older turns

    # --- Orchestrator & decomposer
    primary_intent: str          # GENERAL_CHAT | OUT_OF_SCOPE | LEGAL_CHAT
    detailed_intents: list[str]  # BEHAVIOR_ANALYSIS | PENALTY_LOOKUP | ADMIN_PROCEDURE
    sub_queries: list[str]
    orchestrator_reasoning: str

    # --- Knowledge retrieval (custom reducers)
    retrieved_docs: Annotated[list[dict], merge_docs]        # top-K per sub-query, de-duplicated
    retrieval_log: Annotated[list[dict], operator.add]       # rewrite, scores, web used?

    # --- Worker outputs (written in parallel)
    legal_analysis: dict[str, Any]
    sanction_details: dict[str, Any]
    admin_procedure_details: dict[str, Any]

    # --- Quality gate
    validation_report: dict[str, Any]
    retry_count: int

    final_response: str
    errors: Annotated[list[str], append_unique]
```

---

## 📁 Folder Structure

```
Agentic-RAG-Traffic-Law/
├── ai/                      # AI Service (LangGraph Agents)
│   ├── agents/             # orchestrator, knowledge, specialists, validator, synthesizer, graph
│   ├── api/                # FastAPI routes: /chat (JSON), /chat/stream (SSE), /health
│   ├── mcp/                # MCP servers (Tavily retrieval, Cohere rerank) + client
│   ├── rag/                # Embeddings, BM25, hybrid retrieval, reranker
│   ├── tools/              # Query rewriting, legal search with web fallback
│   ├── schemas/            # Pydantic structured-output schemas
│   ├── infrastructure/     # Config, LLM router, conversation memory
│   ├── util/               # Legal chunking, Qdrant indexing
│   └── main.py             # FastAPI AI service entry point
├── backend/                 # Web Backend (FastAPI Gateway)
│   ├── app/
│   │   ├── api/            # Auth, sessions, chat (SSE proxy)
│   │   ├── core/           # Config, database, security, rate limiting
│   │   ├── models/         # SQLAlchemy ORM models
│   │   ├── schemas/        # Request/response models
│   │   └── services/       # AI service client
│   ├── alembic/            # Database migrations
│   └── tests/              # pytest suite (SQLite + fakes, no API keys needed)
├── frontend/               # React UI (Vite) + Nginx config
│   └── src/
├── data/
│   ├── processed/          # 33 Markdown legal documents (source: vbpl.vn)
│   └── metadata/           # Traffic law documents filtered by title
├── scripts/                # Infra check, retrieval evaluation, CLI chat clients
├── .github/workflows/      # CI: backend tests, frontend tests/build, Docker builds
├── docker-compose.yml      # Microservices orchestration (infra + "app" profile)
└── .env.example            # Configuration template
```

---

## ⚡ Getting Started

### Prerequisites
* Docker & Docker Compose installed (allocate ≥ 6 GB RAM to Docker).
* Python 3.12 (only needed once, to build the vector index).
* API Keys for: Google Gemini, Cohere, Tavily (optional for web fallback), DeepSeek (optional).

### Quick Start (Docker Compose)
1. Clone the repository:
   ```bash
   git clone https://github.com/KhoiDang-KHDL/Agentic-RAG-Traffic-Law.git
   cd Agentic-RAG-Traffic-Law
   ```

2. Create a `.env` file in the root directory from the template, then fill in your keys:
   ```bash
   cp .env.example .env
   python -c "import secrets; print(secrets.token_hex(32))"   # paste into JWT_SECRET_KEY
   ```
   ```env
   # LLM API Keys
   GEMINI_API_KEY=your_gemini_api_key
   COHERE_API_KEY=your_cohere_api_key
   DEEPSEEK_API_KEY=                     # optional

   # External Tools (Optional)
   TAVILY_API_KEY=your_tavily_api_key

   # Auth
   JWT_SECRET_KEY=your_64_char_hex_secret

   # DB configs (container hostnames are set automatically by docker-compose)
   POSTGRES_USER=postgres
   POSTGRES_PASSWORD=change-me
   POSTGRES_DB=traffic_law
   DATABASE_URL=postgresql+asyncpg://postgres:change-me@127.0.0.1:5432/traffic_law
   REDIS_URL=redis://127.0.0.1:6379/0
   QDRANT_URL=http://127.0.0.1:6333
   ```

3. Start the infrastructure (PostgreSQL, Redis, Qdrant):
   ```bash
   docker compose up -d
   ```

4. Build the knowledge base — chunk the documents and index them into Qdrant (one time, ~30 minutes on CPU):
   ```bash
   python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\Activate.ps1
   pip install -r ai/requirements.txt
   python -m ai.util.legal_chunker
   python -m ai.util.qdrant_indexer
   ```

5. Spin up all application services using Docker Compose:
   ```bash
   docker compose --profile app up -d --build
   docker compose --profile app ps        # wait until every service is "healthy"
   ```

6. The application services will be available at:
   * **Frontend**: `http://127.0.0.1:3000`
   * **Qdrant Dashboard**: `http://127.0.0.1:6333/dashboard`
   * Web Backend and AI Service are internal-only; to call them directly, run them locally (below) and open `http://127.0.0.1:8000/docs` / `http://127.0.0.1:8001/docs`.

### Local Development & Tests
| Task | Command |
| :--- | :--- |
| AI service (`:8001`) | `uvicorn ai.main:app --port 8001` |
| MCP servers (`:8100`, `:8200`) | `python -m ai.mcp.retrieval` · `python -m ai.mcp.rerank` |
| Web backend (`:8000`) | `cd backend && pip install -r requirements-dev.txt && alembic upgrade head && uvicorn app.main:app --port 8000` |
| Frontend (`:5173`) | `cd frontend && npm install && npm run dev` |
| Backend tests | `cd backend && pytest` |
| Frontend tests | `cd frontend && npm test` |
| Chat from the terminal | `python scripts/chat_cli.py` |
| Retrieval evaluation | `python scripts/eval_retrieval.py --rewrite` |

### Limitations
* Free-tier Gemini quotas are per day; one legal question costs about 5–7 LLM calls.
* The knowledge base contains 33 documents; laws issued after data collection are only reachable through the web fallback (clearly labeled as web sources).
