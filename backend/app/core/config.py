"""Application settings, loaded from environment variables and `.env`.

Fields without a default are required: the app refuses to start without them.
Env var names match field names case-insensitively (APP_NAME -> app_name).
"""

from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_SECRETS = {"", "change-me", "changeme", "secret"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Universal AI SQL"
    environment: Literal["development", "production", "test"] = "development"
    log_level: str = "INFO"
    log_json: bool = False  # one JSON object per line; enable in production
    cors_origins: list[str] = ["http://localhost:5173"]
    app_database_url: str  # postgresql+asyncpg://user:pass@host:port/db

    # Auth
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24

    # Fernet key used to encrypt customer database credentials at rest.
    encryption_key: str

    # Customer database access
    customer_db_connect_timeout_s: float = 5.0
    customer_db_statement_timeout_s: float = 30.0
    customer_db_max_rows: int = 1000
    # SQLite connections may only open files inside this directory (empty = SQLite disabled).
    sqlite_allowed_dir: str = ""

    # LLM providers, tried in this order; providers without credentials are skipped.
    llm_providers: list[str] = ["groq", "openrouter", "ollama"]
    llm_timeout_s: float = 60.0
    llm_max_retries: int = 2
    llm_temperature: float = 0.0

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_base_url: str = "https://api.groq.com/openai/v1"

    openrouter_api_key: str = ""
    openrouter_model: str = "meta-llama/llama-3.3-70b-instruct"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    ollama_enabled: bool = True
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5-coder:7b"

    # Embeddings for schema retrieval. The model must produce 384-dim vectors (the pgvector
    # column size): sentence-transformers/all-MiniLM-L6-v2 in-process, or Ollama's all-minilm.
    embeddings_enabled: bool = True
    embedding_provider: Literal["huggingface", "ollama"] = "huggingface"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_device: str = "cpu"  # huggingface only: "cuda" / "mps" if available

    # Query pipeline
    query_mode: Literal["pipeline", "agent"] = "pipeline"
    query_max_retries: int = 2  # self-correction attempts after a failed SQL
    agent_max_steps: int = 8
    chat_context_turns: int = 6  # earlier turns of a chat replayed to the model (0 = no memory)
    retrieval_top_k: int = 6
    full_schema_max_tables: int = 15  # below this, skip retrieval and send the whole schema
    send_rows_to_llm: bool = True  # False: the summarizer sees only column names and counts
    llm_rows_sample: int = 20

    # Rate limits (per user, or per IP when anonymous), requests per minute
    rate_limit_login_per_min: int = 10
    rate_limit_query_per_min: int = 30

    @model_validator(mode="after")
    def _check_production_secrets(self) -> "Settings":
        if self.environment == "production":
            if self.jwt_secret.lower() in _PLACEHOLDER_SECRETS or len(self.jwt_secret) < 32:
                raise ValueError("JWT_SECRET must be a random value of at least 32 characters")
            if self.encryption_key.lower() in _PLACEHOLDER_SECRETS:
                raise ValueError("ENCRYPTION_KEY must be set to a real Fernet key")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]  (values come from env)
