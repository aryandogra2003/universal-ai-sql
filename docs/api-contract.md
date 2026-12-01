# API Contract (v1)

The single source of truth between the frontend and backend. Base URL: `http://localhost:8000`.
All bodies are JSON. Authenticated routes need `Authorization: Bearer <token>`.
Errors always look like: `{"detail": "human readable message"}` with a proper status code.

If you want to change something here, change this file first, then tell Claude so the frontend follows.

## Health (Module 0)
`GET /api/health` → `200 {"status": "ok", "db": "ok" | "down"}`

## Auth (Module 2)
`POST /api/auth/register` `{email, password, full_name}` → `201 User`
`POST /api/auth/login` `{email, password}` → `200 {"access_token": str, "token_type": "bearer"}`
`GET /api/auth/me` → `200 User`

```ts
User = { id: string; email: string; full_name: string; created_at: string }
```

## Workspaces (Module 2)
`GET /api/workspaces` → `200 Workspace[]`
`POST /api/workspaces` `{name}` → `201 Workspace`

`POST /api/workspaces/{id}/members` `{email, role}` → `201 Member` (needs `X-Workspace-Id` = same id, role admin+;
can't grant a role above your own; `404` unknown email, `409` already a member)

```ts
Workspace = { id: string; name: string; role: "owner" | "admin" | "analyst" | "viewer" }
Member = { user_id: string; email: string; full_name: string; role: Workspace["role"] }
```
Registering also creates a personal workspace (`"<full_name>'s workspace"`) owned by the new user.

All routes below take the header `X-Workspace-Id: <id>`.
Errors: `401` missing/invalid token, `400` missing header, `404` not a member of that workspace,
`403` role too low. Role ranks: viewer < analyst < admin < owner.

## Connections (Module 3)
`GET /api/connections` → `200 Connection[]`
`POST /api/connections` `ConnectionCreate` → `201 Connection`
`POST /api/connections/test` `ConnectionCreate` → `200 {"ok": bool, "message": str, "latency_ms": number}`
`DELETE /api/connections/{id}` → `204`

```ts
ConnectionCreate = {
  name: string; dialect: "postgres" | "mysql" | "sqlite";
  host: string; port: number; database: string; username: string; password: string;
}
Connection = Omit<ConnectionCreate, "password"> & {
  id: string; created_at: string; schema_synced_at: string | null;
}
```

## Schema (Module 4)
`POST /api/connections/{id}/sync-schema` → `200 {"tables": number, "columns": number, "relations": number}`
`GET /api/connections/{id}/schema` → `200 Schema`

```ts
Schema = { tables: Table[]; relations: Relation[] }
Table = { name: string; schema: string; row_estimate: number | null; description: string | null; columns: Column[] }
Column = { name: string; type: string; nullable: boolean; is_primary_key: boolean }
Relation = { from_table: string; from_column: string; to_table: string; to_column: string }
```

## Query (Modules 6–8, 10)
`POST /api/query` `{connection_id, question}` → `200 QueryResult`

```ts
QueryResult = {
  id: string; question: string;
  status: "success" | "error" | "rejected" | "clarification";
  sql: string | null;
  columns: string[]; rows: unknown[][]; row_count: number; truncated: boolean;
  summary: string | null;
  chart: { type: "bar" | "line" | "pie" | "none"; x: string; y: string } | null;
  clarification: string | null;   // Module 10: agent asks the user something
  error: string | null;
  steps: Step[];
  usage: { prompt_tokens: number; completion_tokens: number; latency_ms: number };
}
Step = {
  name: "intent" | "retrieve_schema" | "generate_sql" | "validate_sql" | "execute" | "interpret" | "retry";
  status: "running" | "done" | "error" | "skipped";
  detail: string | null;          // e.g. "retrieved 4 tables", validator error text
  duration_ms: number | null;
}
```

### Streaming (Module 8)
`WS /api/query/stream?token=<jwt>&workspace_id=<id>`
Client sends once: `{"connection_id": str, "question": str}`
Server sends events, one JSON per message:
```ts
{ type: "step"; step: Step }          // sent on start and on finish of each step
{ type: "sql"; sql: string }
{ type: "result"; result: QueryResult } // final, then server closes
{ type: "error"; error: string }        // final, then server closes
```

## History (Module 8)
`GET /api/history?connection_id=&limit=50` → `200 HistoryItem[]`
`GET /api/history/{id}` → `200 QueryResult`

```ts
HistoryItem = { id: string; question: string; status: QueryResult["status"]; sql: string | null; created_at: string; connection_id: string }
```
