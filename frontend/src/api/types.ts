// Mirrors docs/api-contract.md. Change the contract first, then this file.

export type Health = { status: 'ok'; db: 'ok' | 'down' }

export type User = { id: string; email: string; full_name: string; created_at: string }
export type Role = 'owner' | 'admin' | 'analyst' | 'viewer'
export type Workspace = { id: string; name: string; role: Role }

export type Dialect = 'postgres' | 'mysql' | 'sqlite'
export type ConnectionCreate = {
  name: string
  dialect: Dialect
  host: string
  port: number
  database: string
  username: string
  password: string
}
export type Connection = Omit<ConnectionCreate, 'password'> & {
  id: string
  created_at: string
  schema_synced_at: string | null
}

export type Column = { name: string; type: string; nullable: boolean; is_primary_key: boolean }
export type Table = {
  name: string
  schema: string
  row_estimate: number | null
  description: string | null
  columns: Column[]
}
export type Relation = { from_table: string; from_column: string; to_table: string; to_column: string }
export type Schema = { tables: Table[]; relations: Relation[] }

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
  question: string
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
}
