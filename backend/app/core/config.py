"""Runtime configuration. All secrets come from the environment, never from code."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="TOS_", extra="ignore")

    env: str = "development"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/transportos"
    redis_url: str = "redis://localhost:6379/0"
    secret_key: str = "dev-only-change-me-0123456789abcdef0123456789abcdef"
    access_token_minutes: int = 60 * 12
    cookie_secure: bool = False
    public_base_url: str = "http://localhost:3000"
    storage_backend: str = "local"  # local | s3
    storage_dir: str = "./storage"
    s3_bucket: str = ""
    s3_endpoint_url: str = ""
    max_upload_mb: int = 10
    signed_url_seconds: int = 300
    # Celery: when False, background jobs run inline (useful for tests / single-process demo)
    use_celery: bool = False
    rate_limit_per_minute: int = 300
    login_rate_limit_per_minute: int = 10
    # Optional LLM adapter for natural-language analytics (server-side only)
    anthropic_api_key: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
