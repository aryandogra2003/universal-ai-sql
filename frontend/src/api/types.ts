// Mirrors the API's response schemas (backend/app/schemas). Change those first, then this file.

export type Health = { status: 'ok'; db: 'ok' | 'down' }

export type User = { id: string; email: string; full_name: string; created_at: string }
export type Role = 'owner' | 'admin' | 'analyst' | 'viewer'
export type Workspace = { id: string; name: string; role: Role }

export type Dialect = 'postgres' | 'mysql' | 'sqlite'
export type SslMode = 'disable' | 'prefer' | 'require' | 'verify-full'
export type ConnectionCreate = {
  name: string
  dialect: Dialect
  host: string
  port: number
  database: string
  username: string
  password: string
  ssl_mode?: SslMode | null // Postgres only; the server defaults it to 'prefer'
}
export type Connection = Omit<ConnectionCreate, 'password' | 'ssl_mode'> & {
  ssl_mode: SslMode | null
  id: string
  created_at: string
  schema_synced_at: string | null
}

export type ConnectionTest = { ok: boolean; message: string; latency_ms: number }

export type Column = {
  name: string
  type: string
  nullable: boolean
  is_primary_key: boolean
  description: string | null
}
export type Table = {
  name: string
  schema: string
  row_estimate: number | null
  description: string | null
  columns: Column[]
}
export type Relation = {
  constraint_name: string
  from_schema: string
  from_table: string
  from_column: string
  to_schema: string
  to_table: string
  to_column: string
}
export type Schema = { tables: Table[]; relations: Relation[] }
export type SyncResult = { tables: number; columns: number; relations: number; changed: boolean; indexed: boolean }

export type StepName =
  | 'intent' | 'retrieve_schema' | 'generate_sql' | 'validate_sql' | 'execute' | 'interpret' | 'retry'
export type Step = {
  name: StepName
  status: 'running' | 'done' | 'error' | 'skipped'
  detail: string | null
  duration_ms: number | null
}
export type QueryResult = {
  id: string
  session_id: string | null // the chat this answer belongs to
  question: string
  resolved_question: string | null // a follow-up rewritten to stand alone, when it differs
  status: 'success' | 'error' | 'rejected' | 'clarification'
  sql: string | null
  columns: string[]
  rows: unknown[][]
  row_count: number
  truncated: boolean
  summary: string | null
  chart: { type: 'bar' | 'line' | 'pie' | 'none'; x: string; y: string } | null
  clarification: string | null
  error: string | null
  steps: Step[]
  usage: { prompt_tokens: number; completion_tokens: number; latency_ms: number }
}
export type HistoryItem = {
  id: string
  question: string
  status: QueryResult['status']
  sql: string | null
  created_at: string
  connection_id: string
  session_id: string | null
}

export type Chat = {
  id: string
  connection_id: string
  title: string
  created_at: string
  updated_at: string
}
export type ChatDetail = Chat & { messages: QueryResult[] }

export type AuditEntry = {
  id: string
  created_at: string
  connection_id: string | null
  connection_name: string
  user_email: string | null
  question: string
  sql: string
  decision: 'executed' | 'rejected' | 'failed'
  reason: string | null
  row_count: number | null
  duration_ms: number | null
  request_id: string | null
}

export type SystemStatus = {
  llm_configured: boolean
  llm_providers: string[]
  embeddings_enabled: boolean
  query_mode: 'pipeline' | 'agent'
  dialects: Dialect[]
  guardrails: { max_rows: number; statement_timeout_s: number; send_rows_to_llm: boolean }
}

/** Messages on WS /api/query/stream. */
export type StreamEvent =
  | { type: 'step'; step: Step }
  | { type: 'sql'; sql: string }
  | { type: 'result'; result: QueryResult }
  | { type: 'error'; error: string }
