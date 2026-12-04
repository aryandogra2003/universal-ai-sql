# Universal AI SQL

Ask questions about your databases in plain English. Universal AI SQL connects to
PostgreSQL, MySQL or SQLite, learns the schema, writes **read-only** SQL with an LLM,
checks it, runs it, and answers with a summary, a chart and the rows, streaming each
step live.

- **Text-to-SQL pipeline** with self-correction: failed SQL (from the validator or the
  database) is fed back to the model and retried. An optional **agent mode** lets the model
  explore the schema with tools.
- **Chats with memory**: follow-ups like "only 2013" or "split it by country" are rewritten
  into a standalone question using the earlier turns, and the earlier SQL is given to the
  model so it can refine it. Safety checks, SQL and steps sit under every answer, collapsed
  until you want to verify them.
- **Schema retrieval (RAG)** over pgvector for large databases: semantic search on table
  "cards", foreign-key join-path expansion, and keyword matching as a fallback.
- **Safety in depth:** SQLGlot AST validation (single SELECT, no DML/DDL anywhere, no
  dangerous functions, no system catalogs, tables/columns checked against the catalog,
  LIMIT enforced), then read-only transactions and statement timeouts at the database, then an
  audit log of every statement.
- **Teams:** workspaces with roles (viewer, analyst, admin, owner), encrypted credentials,
  query history, admin audit view.
- **LLM providers:** Groq, OpenRouter and Ollama with retries and automatic fallback, plus
  token and latency accounting.
- **Operations:** JSON logs with request IDs, Prometheus metrics, rate limiting, Docker
  images, CI, and an evaluation harness.

## Architecture

```
browser ──► web (nginx: SPA + /api proxy, WebSocket) ──► backend (FastAPI)
                                                          ├── app DB: Postgres + pgvector (users, catalog, embeddings, history, audit)
                                                          ├── customer DBs: Postgres / MySQL / SQLite (read-only)
                                                          └── LLMs: Groq → OpenRouter → Ollama (embeddings: all-MiniLM-L6-v2, in-process)

question ─► intent ─► retrieve schema ─► generate SQL ─► validate ─► execute ─► interpret
                                             ▲              │            │
                                             └── retry with the error ◄──┘
```

| Part | Tech |
|---|---|
| API | Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, SQLGlot |
| App database | PostgreSQL 16 + pgvector |
| Customer databases | asyncpg, aiomysql, aiosqlite |
| Frontend | React 19, TypeScript, Vite, Tailwind, TanStack Query |
| Deploy | Docker images (non-root), nginx, Docker Compose, GitHub Actions |

## Quick start (full stack in Docker)

Prerequisites: Docker. For answers you need an LLM: a [Groq](https://console.groq.com) or
[OpenRouter](https://openrouter.ai) API key, or a local [Ollama](https://ollama.com).

```bash
cp backend/.env.example backend/.env
# Edit backend/.env: set JWT_SECRET and ENCRYPTION_KEY (commands are in the file)
# and GROQ_API_KEY / OPENROUTER_API_KEY, or pull a local model: ollama pull qwen2.5-coder:7b
# Schema embeddings (sentence-transformers/all-MiniLM-L6-v2) run inside the API; the Docker
# image ships with the model, and local development downloads it (~90 MB) on the first sync.

docker compose --profile app up -d --build
```

Open http://localhost:8080 (set `WEB_PORT` to change it), create an account, then add a
connection. The bundled Chinook sample database is reachable from the app at host
`customerdb`, port `5432`, database/user/password `chinook`.

## Development

```bash
docker compose up -d                       # app DB on :5432, Chinook on :5433

cd backend
cp .env.example .env                       # set the secrets as above
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload       # http://localhost:8000/docs

cd ../frontend
cp .env.example .env
npm install
npm run dev                                # http://localhost:5173
```

In development the connection form has a one-click "Use Chinook sample" (localhost:5433).
Optional MySQL sample: `docker compose --profile mysql up -d` (Chinook on :3307).

### Hosted Postgres (Supabase, Neon)

Paste the provider's `postgresql://` connection string into the connection form; it fills in
the fields and picks an SSL mode. Pooled endpoints work: the connector disables prepared
statement caching and names every statement uniquely, which transaction-mode poolers need.

| | Supabase | Neon |
|---|---|---|
| Where to copy it | Connect → **Session pooler** (or Transaction pooler, port 6543) | Connection details (pooled or direct) |
| SSL mode | `require` (certificate is signed by Supabase's own CA) | `require` or `verify-full` |
| Gotcha | `db.<ref>.supabase.co` is IPv6 only; use the pooler host | Suspended computes take a moment to wake on first connect |

Connect with a read-only role rather than `postgres` / the owner role, for example:

```sql
CREATE ROLE ai_reader LOGIN PASSWORD '...';
GRANT USAGE ON SCHEMA public TO ai_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO ai_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO ai_reader;
```

On Supabase the pooler username is `ai_reader.<project-ref>`.

### Tests and quality

```bash
cd backend
uv run pytest            # unit + integration tests (separate appdb_test database; MySQL tests skip if :3307 is down)
uv run ruff check . && uv run ruff format --check .
uv run alembic check     # models and migrations agree

cd ../frontend
npm run lint && npm run build
```

### Evaluation

A golden set of 20 Chinook questions with gold SQL measures execution accuracy (result
sets compared order-insensitively), latency and tokens for each strategy:

```bash
cd backend
uv run python -m eval.run                          # v1 (whole schema) vs rag vs pipeline vs agent
uv run python -m eval.run --modes pipeline --limit 5
uv run python -m eval.run --oracle                 # harness self-check: must be 100%
```

## Configuration

Every setting is documented in [`backend/.env.example`](backend/.env.example). Important ones:

| Setting | Purpose |
|---|---|
| `JWT_SECRET`, `ENCRYPTION_KEY` | Required secrets. In `ENVIRONMENT=production` placeholders are refused at startup. |
| `LLM_PROVIDERS` | Fallback order; providers without credentials are skipped. |
| `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL` | `huggingface` + `sentence-transformers/all-MiniLM-L6-v2` (default, in-process) or `ollama` + `all-minilm`. Must be 384-dim. |
| `QUERY_MODE` | `pipeline` (default) or `agent`. |
| `SEND_ROWS_TO_LLM` | `false` keeps row values away from the model (it summarizes from column names and counts). |
| `SQLITE_ALLOWED_DIR` | Enables SQLite; files must live inside this directory. |
| `RATE_LIMIT_*` | Per-user/IP limits for login and questions. |

The API is described by its OpenAPI schema: run the backend and open http://localhost:8000/docs.

## Security notes

- Passwords are hashed with Argon2, sessions use signed JWTs, and every workspace-scoped
  endpoint checks membership and role.
- Customer credentials are encrypted at rest (Fernet) and never returned by the API.
- Use a **read-only database user** for every connection. The app also enforces read-only
  transactions, statement timeouts and SQL validation, but the database's own permissions
  are the strongest layer.
- Connection tests open network connections to user-supplied hosts. When exposing the app
  to untrusted users, restrict egress (allow-list or firewall) to prevent SSRF into your network.
- With `SEND_ROWS_TO_LLM=true` (default), up to `LLM_ROWS_SAMPLE` result rows are sent to the
  configured LLM provider to write the summary.
- Chat memory replays only your earlier questions and the SQL, never result rows or
  summaries, so text stored in a customer's data can't steer later answers. Chats are
  private to the user who started them.
- The API runs one worker per container: rate limits and connection pools are per process.
  Before running several replicas, move rate limiting to a shared store (e.g. Redis).
