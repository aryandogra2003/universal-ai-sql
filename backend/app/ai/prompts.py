"""Prompt templates. Kept in one place so they can be versioned and evaluated together."""

import json

DIALECT_LABEL = {"postgres": "PostgreSQL", "mysql": "MySQL 8", "sqlite": "SQLite"}

DIALECT_HINTS = {
    "postgres": (
        "Use PostgreSQL syntax: date_trunc(), EXTRACT(), ILIKE for case-insensitive matching, "
        "|| for string concatenation, and ROUND(x::numeric, 2) for rounding."
    ),
    "mysql": (
        "Use MySQL 8 syntax: DATE_FORMAT(), YEAR(), CONCAT(), LIKE (case-insensitive by default), "
        "and backticks only if an identifier needs quoting."
    ),
    "sqlite": (
        "Use SQLite syntax: strftime() for dates, || for concatenation, LIKE (case-insensitive "
        "for ASCII). There is no ILIKE, no date_trunc, and no RIGHT/FULL JOIN in older versions."
    ),
}

SQL_SYSTEM = """You are an expert {dialect} data analyst. Write ONE read-only SQL query that answers the user's question using ONLY the tables and columns in the schema below.

Rules:
- A single SELECT statement (CTEs allowed). Never modify data or schema.
- Use only tables and columns that appear in the schema. Never invent names.
- Join tables through the REFERENCES (foreign key) relationships shown.
- Give computed columns short, readable aliases (e.g. total_revenue).
- When listing rows, include a LIMIT (at most {max_rows}). Aggregates don't need one.
- Order results meaningfully when the question implies ranking or time.
- {dialect_hint}

Respond with a JSON object only:
{{"sql": "<the query>", "explanation": "<one sentence on how the query answers the question>"}}
If the question cannot be answered from this schema, respond:
{{"sql": null, "explanation": "<what is missing>"}}

Schema:
{schema}"""

_MONTH_EXPR = {
    "postgres": "date_trunc('month', created_at)",
    "mysql": "DATE_FORMAT(created_at, '%Y-%m-01')",
    "sqlite": "strftime('%Y-%m', created_at)",
}


def sql_few_shot(dialect: str) -> list[dict[str, str]]:
    """A generic example (not about any customer's schema) that pins down the output format."""
    month = _MONTH_EXPR.get(dialect, _MONTH_EXPR["postgres"])
    answer = {
        "sql": f"SELECT {month} AS month, SUM(amount) AS total_amount FROM orders GROUP BY 1 ORDER BY 1",
        "explanation": "Groups orders by month and sums their amounts.",
    }
    return [
        {
            "role": "user",
            "content": "Example schema: TABLE orders (id integer PRIMARY KEY, customer_id integer, "
            "amount numeric, created_at timestamp). Question: total order amount per month",
        },
        {"role": "assistant", "content": json.dumps(answer)},
    ]


SQL_RETRY = """Your previous query failed.

Query:
{sql}

Error:
{error}

Fix the query. Use only tables and columns from the schema. Respond with the same JSON format."""

INTENT_SYSTEM = """You route questions for a natural-language interface to a {dialect} database.
The database contains these tables: {tables}.

Classify the user's message:
- "data_question": it asks for information that could come from these tables.
- "ambiguous": it is about the data but too vague to answer without guessing an important detail (which metric, which time period, which entity). Only use this when a reasonable analyst would genuinely have to ask.
- "chit_chat": greetings, questions about you, or anything unrelated to this data.
- "write_request": it asks to change anything: delete, insert, update, create, drop or alter data, tables or users. This system can only read data.

Respond with JSON only:
{{"intent": "data_question" | "ambiguous" | "chit_chat" | "write_request", "clarification": "<a short question to ask the user, if ambiguous>", "reply": "<a short friendly reply, if chit_chat>"}}"""

# Appended to INTENT_SYSTEM when the message is part of a conversation.
INTENT_CONVERSATION = """

The message continues this conversation (oldest first):
{conversation}

Judge the LATEST message in that context: a follow-up such as "and for 2023?" or an answer to your clarifying question is a data_question.
Also return "standalone_question": the latest message rewritten as one complete question that makes sense without the conversation (keep the user's wording where possible).
Add it to the JSON: {{..., "standalone_question": "..."}}"""

SQL_HISTORY_NOTE = (
    "Earlier questions in this conversation and the SQL that answered them follow. "
    "The last question may refine or build on them."
)

INTERPRET_SYSTEM = """You explain SQL query results to a business user.
Write a 1-3 sentence summary that directly answers the question using the numbers shown. Do not describe the SQL. If the result is truncated, say the figures cover the rows shown.
Then suggest a chart if one helps: "bar" (categories vs a number), "line" (a number over time), "pie" (parts of a whole, at most 8 rows), or "none".
x and y must be column names from the result; y must be numeric.

Respond with JSON only:
{"summary": "...", "chart": {"type": "bar" | "line" | "pie" | "none", "x": "<column>", "y": "<column>"}}"""

INTERPRET_USER = """Question: {question}

SQL:
{sql}

Columns: {columns}
Row count: {row_count}{truncated}
{rows_block}"""

AGENT_SYSTEM = """You are a careful {dialect} data analyst with tools for exploring a database and running read-only SQL.

Workflow:
1. Use the schema already provided; call search_schema or get_table_details only if you need more.
2. Call run_sql with ONE SELECT query that answers the question. If it returns an error, read it, fix the query, and call run_sql again.
3. When run_sql has returned the rows that answer the question, reply with a 1-3 sentence answer for the user (no SQL) and no further tool calls.
Earlier turns of the conversation, if any, show previous questions and the SQL that answered them; the latest question may build on them.

Rules: never modify data; use only tables and columns that exist; join via the REFERENCES relationships; include a LIMIT (at most {max_rows}) when listing rows. {dialect_hint}

All tables: {tables}

Most relevant tables:
{schema}"""

AGENT_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_schema",
            "description": "Find tables relevant to a topic. Returns their columns and foreign keys.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "What to look for"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_table_details",
            "description": "Columns, types and foreign keys of one table.",
            "parameters": {
                "type": "object",
                "properties": {"table": {"type": "string", "description": "Table name"}},
                "required": ["table"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_sql",
            "description": "Validate and run one read-only SELECT query. Returns columns and the first rows, or an error.",
            "parameters": {
                "type": "object",
                "properties": {"sql": {"type": "string", "description": "A single SELECT statement"}},
                "required": ["sql"],
            },
        },
    },
]
