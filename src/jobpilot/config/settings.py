"""Settings from the environment (and a local .env). Secrets are never given defaults."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+asyncpg://jobpilot:jobpilot@localhost:5432/jobpilot"
    mcp_transport: Literal["stdio", "streamable-http"] = "stdio"
    llm_provider: str = "anthropic"
    llm_model: str = ""
    anthropic_api_key: SecretStr | None = None  # read from .env; never logged or returned
    artifact_storage: Literal["local"] = "local"
    artifact_dir: str = "./var/artifacts"
    scheduler_enabled: bool = False
    discovery_max_concurrency: int = Field(5, ge=1, le=50)
    source_request_timeout_seconds: float = Field(20, gt=0)
    source_max_redirects: int = Field(8, ge=0, le=20)
    source_max_retries: int = Field(3, ge=0, le=10)
    config_path: str = ""  # default: jobpilot.config.yaml at the repo root
    gmail_token_path: str = "./var/secrets/gmail_token.json"
    gmail_client_secret_path: str = "./var/secrets/gmail_client.json"
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
