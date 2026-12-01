"""
App settings, read from environment variables / the `.env` file.

- BaseSettings reads each field from the env (field `app_name` <- `APP_NAME`,
  case-insensitive) and validates/converts the type. Bad or missing values crash
  at startup on purpose (fail fast).
- Field with a default = optional. Field without a default = required.
- Field names MUST match the env var names: a typo means the env value is
  silently ignored and the default is used.
- Lists come from env as JSON: CORS_ORIGINS=["http://a","http://b"]
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Universal AI SQL"
    cors_origins: list[str] = ["http://localhost:5173"]
    app_database_url: str  # required: postgresql+asyncpg://user:pass@host:port/db

    # --- Auth (Module 2) ---
    # Secret used to SIGN tokens. Anyone who knows it can forge a login for any user,
    # so it's required, long, random, and never committed.
    # Generate one: python -c "import secrets; print(secrets.token_urlsafe(48))"
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24  # 1 day


# @lru_cache: build Settings() once, return the same object on every later call.
@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]  (values come from env)
