# 🚦 Agentic RAG Traffic Law Assistant (Vietnam)


**An End-to-End Agentic AI system engineered to decompose and resolve complex, compound traffic law queries in Vietnam. Built with LangGraph for parallel multi-agent orchestration, Model Context Protocol (MCP) for modular tool serving, a hybrid search + web fallback retrieval pipeline, and a code-based validator that verifies every fine amount against the source law before answering.**

> ⚠️ Answers are for reference only and do not replace official legal advice.

---

## 📷 Demo
[Video](https://drive.google.com/drive/folders/1fKrYag3wiczpAImzDpVlsN0uA_jdtEwO?usp=drive_link)


### Login Screen
![Login](img/Login%20Screen.png)

### Chat Interface 
![Chat Query](img/Chat%20Interface.png)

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

## 🌟 Key Features

### 1. Structure-Aware Legal Chunking
Vietnamese laws follow a fixed hierarchy — Chương (chapter) → Mục (section) → Điều (article) → Khoản (clause) → Điểm (item) — so chunks are cut along that hierarchy instead of by a fixed length.

* **What gets indexed:** [legal_chunker.py](ai/util/legal_chunker.py) walks through each of the 33 Markdown documents line by line and emits one **parent** per article, one **child** per clause, plus separate chunks for appendices: 5,023 chunks in total (835 parents · 3,937 children · 245 appendix · 6 unstructured). Before parsing, text is normalized to Unicode NFC, and article headings are detected in every form found in the source files (`Điều 5.`, `# Điều 5`, `- Điều 5`, `**Điều 5**`).
* **Sized for the embedding model:** the model reads at most 256 tokens, so clauses over 1,000 characters are broken into ~800-character pieces that overlap slightly. After this, only 1.1% of the indexed chunks are longer than the model can read.
* **Every child carries its article title:** the title is written in front of the clause text before embedding. Clauses rarely repeat the vehicle type, so without the title a "motorbike" clause and a "car" clause with the same wording would look identical to the search engine:
  ```text
  [Điều 7: Xử phạt, trừ điểm giấy phép lái của người điều khiển xe mô tô, xe gắn máy, ...] 7. Phạt tiền từ 4.000.000 đồng đến 6.000.000 đồng đối với người điều khiển xe thực hiện một trong các hành vi vi phạm sau đây: ...
  ```
* **Small chunks for searching, full context for answering:** retrieval works on the small pieces, but before a document reaches an agent the clause is rebuilt in full from its pieces, labeled with its article title, and accompanied by the article's extra clauses on license-point deductions and license suspension. That is how a question like "how many points do I lose?" gets answered even when search only hit the fine clause.

```
Nghị định 168/2024/NĐ-CP (Markdown)
 └── Parent: Điều 7 — penalties for motorbike riders
      ├── Child: Khoản 7 "Phạt tiền từ 4.000.000 đồng đến 6.000.000 đồng ..."   → title-prefixed → Qdrant
      ├── Child: Khoản 2, phần 1/3 · 2/3 · 3/3                             → stitched back into one clause at answer time
      └── Child: Khoản 13 (license-point deductions)                       → attached automatically as supplementary context
```

### 2. Multi-Stage Hybrid Search
A query goes through four stages before any agent sees a document:
* **Rewrite into legal language.** Users write *"vượt đèn đỏ"*; the law says *"không chấp hành hiệu lệnh của đèn tín hiệu giao thông"*. Users write *"xe máy"*; the law says *"xe mô tô, xe gắn máy"*. An LLM rewrites each question first — on a 12-question test set this lifted hit@5 after reranking from 9/12 to **12/12** and MRR from 0.67 to **0.88**.
* **Search two ways at once.** A semantic search in [Qdrant](https://qdrant.tech/) (Vietnamese model `huyydangg/DEk21_hcmute_embedding`, 768 dimensions, cosine, with `pyvi` word segmentation on both chunks and queries) runs alongside a BM25 keyword search (lower-cased, punctuation removed, word bigrams) that catches exact legal terms. Each returns its top 30.
* **Merge by rank.** [hybrid_retrieval.py](ai/rag/hybrid_retrieval.py) combines the two lists with Reciprocal Rank Fusion (k = 60), which only looks at positions, so the very different BM25 and cosine scores never need to be put on the same scale.
* **Rerank and cut.** The 30 best merged candidates are scored by [Cohere Rerank](https://cohere.com/) `rerank-v3.5` and the top 5 are kept. If Cohere is unavailable, the RRF order is used as-is rather than returning nothing.

A single setting, `SCORE_THRESHOLD = 0.4`, decides when the local results are too weak and the web should be consulted.

### 3. Tools as MCP Microservices
External services are not called from inside the agent code; each one sits behind its own **MCP server** (MCP SDK 2.x, Streamable HTTP at `/mcp`) that the AI service talks to over the network:
* **`mcp-retrieval` — web search via [Tavily](https://tavily.com/).** One `basic` search per fallback (1 credit), limited to trusted legal sites (`vbpl.vn`, `chinhphu.vn`, `thuvienphapluat.vn`, `luatvietnam.vn`). Tavily already returns a relevant excerpt of each page, so nothing has to be scraped. The API key exists only in this server's environment and never appears in a URL.
* **`mcp-rerank` — Cohere `rerank-v3.5`**, used to order web results before they are handed to the agents.
* **Failing safely:** no key, no credits left, a 429, or a server that is down — in every case the web step is skipped and the answer is built from the local corpus.

### 4. Compound Questions & Web Fallback
* **One question, several answers.** *"Xe máy chở 3 và vượt đèn đỏ bị phạt bao nhiêu?"* contains two violations. The orchestrator turns it into two sub-questions (carrying 3 people; running a red light) without paraphrasing the user's words, and it uses the conversation memory to turn follow-ups like *"Còn ô tô thì sao?"* into complete questions.
* **Sub-questions run side by side.** The knowledge node rewrites and searches all sub-questions at the same time; if one fails, the others still return. A custom state reducer then keeps the best K documents **for each** sub-question and drops duplicates.
* **The web only when needed.** A sub-question goes to the web only if its best reranked score is under `0.4`. Pages found there are marked `origin="web"` with their URL, agents are told to trust the local legal texts first, and whenever a web page was used the final answer ends with a code-generated note that some information came from the web and may be outdated.

### 5. Validator: Checking Answers Against the Law
Before anything is written for the user, a **Validator node** inspects the agents' structured outputs with plain Python — no LLM call, so it adds no cost and almost no delay.

**What it checks:**
* **Behavior analysis** — there is at least one finding; each "violation" verdict names its legal basis and its numbered sources `[n]`; no `[n]` points to a document that was never retrieved.
* **Penalty lookup** — each penalty has a legal basis and a valid source; `fine_min` is not greater than `fine_max`; and the amount is found **word for word in the cited legal text** (`amount_verified`). A made-up figure fails here no matter how believable it is. An empty result is accepted only with an `unresolved_reason`.
* **Administrative procedure** — the answer lists required documents **or** steps (a "which papers do I need?" question legitimately has no steps), cites a legal basis, and references only real sources.

**What happens on failure:**
* Only the agents that failed are sent back — in parallel — each with the validator's comments about its own output.
* `retry_count` caps the loop at `AGENT_MAX_RETRIES` (1 by default, to save free-tier LLM calls). When retries run out, the synthesizer still answers, and a warning generated by code — not by the LLM — is appended.

### 6. Streaming, Memory & Hardening
* **Tokens stream per request.** The API reads `graph.astream(stream_mode=["updates", "messages", "values"])` and forwards only the synthesizer's tokens. Nothing is shared between requests, so two users asking at once can never see each other's text. A `step` event is also sent each time an agent finishes, which the UI shows as progress.
* **Short-term memory in Redis.** Recent messages of each session are kept as-is and older ones are condensed into a summary by an LLM. If Redis goes down, the bot keeps answering, just without context.
* **A gateway that keeps data consistent.** The question and its answer are written to PostgreSQL together, in one transaction, and only once the AI has finished — a failed request leaves no half-saved conversation. Around it: JWT access/refresh tokens with rotation, bcrypt-hashed passwords, rate limits per user and per IP in Redis, and client IPs read from an `X-Forwarded-For` header that Nginx overwrites so it cannot be spoofed.
* **Model fallback chain.** Each agent role reads its model from configuration; when a model returns 429/503 or times out, the router moves on to the next free-tier Gemini model (`gemini-3.5-flash-lite` → `gemini-3.1-flash-lite` → … → `gemini-2.5-flash`).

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
