# Universal AI SQL — Build Roadmap

**Who builds what**
- **You:** backend (FastAPI) + AI layer. This is the learning track.
- **Claude:** frontend (React), built in step with your modules against `docs/api-contract.md`.
  The frontend has a mock mode, so it works before your endpoints exist. When you finish a
  module, we flip that feature from mock to real.

**Rhythm for every module**
1. Read the module brief (goal, concepts, tasks, done-when).
2. Code along: Claude writes each file with a concept explainer and leaves the key lines as
   `___` (`TODO n` + hint). You fill them in and run it. Ask for hints or explanations any time.
   Blanks get bigger as you go, so by Phase 3 you're writing whole functions.
3. Tell Claude "module N done" → code review → **quiz** (5–8 questions: concepts, code reading, debugging).
4. Pass the quiz → move on. Miss questions → short targeted review, then retry those.

**Stack (decided)**
| Part | Choice |
|---|---|
| Backend | Python 3.11, FastAPI, Pydantic v2, `uv` for deps |
| App DB | PostgreSQL 16 + pgvector, SQLAlchemy 2.0 (async), Alembic |
| Sample customer DB | Chinook (music store: customers, invoices, tracks) on Postgres; MySQL later |
| SQL tooling | SQLGlot |
| LLMs | Groq (primary), OpenRouter (fallback), Ollama (local + embeddings) |
| Frontend | React + Vite + TypeScript + Tailwind + TanStack Query |
| Infra | Docker Compose |

---

## Phase 1 — Foundations ✅
> Module 0: built by you (passed quiz). Modules 1–2: built by Claude. Read
> `docs/phase1-walkthrough.md` before Module 3. Frontend F0–F1 live.

### Module 0 · Project setup & local infra
- **Goal:** FastAPI app running, Postgres+pgvector and a sample customer DB in Docker.
- **Concepts:** ASGI, FastAPI app factory, `pydantic-settings`, `.env`, Docker Compose services/volumes/healthchecks.
- **Tasks:** `backend/` with `uv init`; `app/main.py` with `GET /api/health`; `app/core/config.py` (Settings);
  `docker-compose.yml` with `appdb` (`pgvector/pgvector:pg16`) and `customerdb` (Postgres loaded with Chinook);
  CORS for `http://localhost:5173`.
- **Done when:** `GET /api/health` returns `{"status":"ok","db":"ok"}` after actually pinging the app DB.

### Module 1 · App database & models
- **Goal:** Persistent platform data.
- **Concepts:** SQLAlchemy 2.0 declarative + async sessions, dependency injection (`Depends`), Alembic migrations, UUID PKs, timestamps.
- **Tasks:** Models `User`, `Workspace`, `WorkspaceMember(role)`, `Connection`, `QueryHistory`; first migration; `get_db` dependency.
- **Done when:** `alembic upgrade head` builds all tables from scratch; you can explain every FK.

### Module 2 · Auth & role-based access
- **Goal:** Users can register/login; every request is scoped to a user + workspace.
- **Concepts:** password hashing (argon2/bcrypt), JWT access tokens, OAuth2 password flow, `get_current_user`, RBAC (owner/admin/analyst/viewer).
- **Tasks:** `/api/auth/register`, `/api/auth/login`, `/api/auth/me`, workspace endpoints, `require_role()` dependency.
- **Done when:** endpoints in the contract work; a viewer cannot create connections (403).

## Phase 2 — Talking to customer databases

### Module 3 · Connector layer
- **Goal:** One interface, many databases.
- **Concepts:** Adapter + Strategy patterns, abstract base classes, connection pooling, encrypting secrets at rest (Fernet), timeouts.
- **Tasks:** `BaseConnector` (`test()`, `introspect()`, `execute(sql, limit, timeout)`, `dialect`); `PostgresConnector`;
  `ConnectionManager` (cache engines per connection id); encrypted credential storage; `/api/connections` CRUD + `/test`.
- **Done when:** you can add the Chinook DB via the API and `/test` succeeds; the stored password is not plaintext.

### Module 4 · Schema discovery & catalog
- **Goal:** Know the customer DB's structure.
- **Concepts:** `information_schema`, SQLAlchemy `inspect()`, foreign-key graphs, schema hashing for drift detection.
- **Tasks:** introspect tables/columns/types/PKs/FKs/row estimates; store in catalog tables (`SchemaTable`, `SchemaColumn`, `SchemaRelation`);
  `/sync-schema` and `GET /schema`.
- **Done when:** Chinook's 11 tables and their FKs show in the frontend schema browser.

## Phase 3 — The AI layer

### Module 5 · LLM provider layer
- **Goal:** Swap Groq / OpenRouter / Ollama without touching the pipeline.
- **Concepts:** Provider pattern, async HTTP, retries with backoff, timeouts, fallback chains, structured (JSON) output, token accounting.
- **Tasks:** `LLMProvider.complete(messages, json_schema=None)`; `GroqProvider`, `OpenRouterProvider`, `OllamaProvider`; `FallbackProvider`.
- **Done when:** killing your Groq key makes requests fall through to OpenRouter, and logs show it.

### Module 6 · Text-to-SQL v1 (no RAG)
- **Goal:** First working NL → SQL.
- **Concepts:** prompt design (system prompt, schema rendering, dialect, few-shot examples), temperature, extracting SQL from model output.
- **Tasks:** `SQLGenerator` that puts the *whole* schema in the prompt; `POST /api/query` returning SQL only.
- **Done when:** 7/10 of the questions in `eval/questions_v1.json` (we'll write it together) produce correct SQL.

### Module 7 · Validation & governance
- **Goal:** Never run anything dangerous.
- **Concepts:** parsing vs regex, ASTs, SQLGlot (`parse_one`, `transpile`, walking expressions), defense in depth, audit logs.
- **Tasks:** reject non-SELECT / multiple statements; check tables/columns exist in catalog; inject/clamp `LIMIT`; dialect transpile;
  read-only DB role + `statement_timeout`; write `AuditLog` rows.
- **Done when:** a test suite of 15 malicious/broken queries is all rejected for the right reason.

### Module 8 · Execution, interpretation & streaming
- **Goal:** Full request: question → SQL → rows → summary, live in the UI.
- **Concepts:** async execution, serializing DB types (Decimal, datetime), WebSockets, event protocols, saving history.
- **Tasks:** `QueryExecutor`, `ResultInterpreter` (summary + chart hint; option to send no rows to the LLM);
  `WS /api/query/stream` emitting the step events in the contract; `QueryHistory` writes.
- **Done when:** the frontend shows each step ticking live and renders the results table + chart.

### Module 9 · RAG over the schema
- **Goal:** Scale to databases with hundreds of tables.
- **Concepts:** embeddings, cosine similarity, pgvector (`vector` column, HNSW index, `<=>`), chunking schema docs, top-k, FK-graph expansion, re-indexing on drift.
- **Tasks:** build a text "card" per table; embed via Ollama `nomic-embed-text`; store in `SchemaEmbedding`;
  `SchemaRetriever.retrieve(question, k)` + join-path expansion; swap v1's whole-schema prompt for retrieved context.
- **Done when:** eval accuracy ≥ v1 while prompt tokens drop measurably (log both).

### Module 10 · Agentic pipeline
- **Goal:** Move from a fixed chain to an agent that reasons and recovers.
- **Concepts:** agent loop vs pipeline, tool calling, state machines, self-correction from errors, max-iteration guards, clarification questions.
- **Tasks:** `IntentAnalyzer` (data question / chit-chat / ambiguous); tools: `search_schema`, `get_table_details`, `run_sql`;
  retry loop feeding validator/DB errors back to the model; hand-rolled first, then optionally rebuild with LangGraph and compare.
- **Done when:** a question that fails on the first try (bad column) gets fixed automatically, visible in the UI steps.

### Module 11 · Evaluation harness
- **Goal:** Measure, don't guess.
- **Concepts:** golden datasets, execution accuracy vs exact match, regression testing for prompts, latency/token/cost metrics.
- **Tasks:** `eval/` runner that compares result sets; report per version (v1, RAG, agent).
- **Done when:** one command prints an accuracy/latency/token table.

## Phase 4 — Production

### Module 12 · More connectors
- MySQL + one of SQLite/SQL Server; dialect-aware prompts; same eval run per DB.

### Module 13 · Deployment & observability
- Dockerfiles, full compose (backend + frontend + DBs), structured logging, request IDs, basic metrics, rate limiting, secrets handling.

---

## Frontend track (Claude) — synced to your modules
| Frontend step | Goes live with |
|---|---|
| F0 · Shell, routing, API client, mock mode, health badge | Module 0 |
| F1 · Login / register / workspace switcher | Module 2 |
| F2 · Connections page (add, test, delete) | Module 3 |
| F3 · Schema browser (tables, columns, relations) | Module 4 |
| F4 · Ask page: question box, SQL viewer, results table | Modules 6–8 |
| F5 · Live step timeline over WebSocket, charts | Module 8 |
| F6 · History page, re-run, audit view | Module 8 |
| F7 · Agent trace view (tool calls, retries) | Module 10 |
