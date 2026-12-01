# Phase 1 walkthrough: read this before Module 3

Modules 1–2 were built for you. Module 3 builds directly on them, so here's what
exists and the pieces you'll use. Every file also has comments explaining the "why".

## Map
```
backend/
  app/core/config.py     Settings (+ JWT_SECRET, token lifetime)
  app/core/db.py         engine, get_sessionmaker(), get_db (one session per request), ping_db
  app/core/security.py   hash_password / verify_password (argon2), create/decode JWT
  app/models/            SQLAlchemy tables (Module 1)
    base.py              Base, UUIDPrimaryKey, Timestamps mixins, constraint naming
    user.py, workspace.py (Role, ROLE_RANK, WorkspaceMember), connection.py, query_history.py
  app/schemas/           Pydantic request/response shapes (what goes over the wire)
  app/api/deps.py        get_current_user -> get_membership -> require_role(min)   <- you'll use this
  app/api/routes/        health.py, auth.py, workspaces.py (APIRouters)
  alembic/               migrations; env.py reads the URL from Settings
  tests/                 pytest: separate appdb_test DB, wiped after every test
```

## Everyday commands (run in `backend/`)
| What | Command |
|---|---|
| Run API | `uv run uvicorn app.main:app --reload` |
| Run tests | `uv run pytest` |
| Apply migrations | `uv run alembic upgrade head` |
| New migration after changing a model | `uv run alembic revision --autogenerate -m "what changed"` → **read the generated file** → `upgrade head` |
| Did I forget a migration? | `uv run alembic check` |

## The 5 patterns Module 3 needs

**1. A protected, workspace-scoped route.** One line of `Depends` gives you the user, the
workspace, and the role check:
```python
@router.post("/api/connections", status_code=201)
async def create_connection(
    body: ConnectionCreate,
    member: WorkspaceMember = Depends(require_role(Role.analyst)),  # 401/400/404/403 handled
    db: AsyncSession = Depends(get_db),
):
    member.workspace_id  # the workspace from the X-Workspace-Id header
    member.user_id       # who is calling
```

**2. Always filter by workspace.** Otherwise one team can read another team's data:
```python
rows = await db.scalars(select(Connection).where(Connection.workspace_id == member.workspace_id))
```
The same goes for fetching one by id: check `conn.workspace_id == member.workspace_id`, and return 404 if they don't match.

**3. Writing.** `db.add(obj)` → `await db.commit()`. Commit once per request, at the end.

**4. Unique violations.** `connections` has UNIQUE(workspace_id, name). Catch
`IntegrityError` on commit → `rollback()` → 409. `routes/auth.py` `register()` does exactly this.

**5. Response schemas hide columns.** `Connection` has `password_encrypted`. Your
`ConnectionOut` schema must simply not include it (see `schemas/auth.py` → `UserOut`).

## Things to try in /docs (5 min, worth it)
1. `POST /api/auth/register`, then `POST /api/auth/login` → copy the `access_token`.
2. Click **Authorize** (top right) → paste the token.
3. `GET /api/workspaces` → copy your workspace `id`.
4. Paste a token into https://jwt.io : you can READ the payload (`sub`, `exp`) without the
   secret. That's why we never put secrets in a JWT.
