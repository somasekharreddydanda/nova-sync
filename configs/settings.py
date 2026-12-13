"""Typed configuration for Nova Sync."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NOVA_",
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = "local"
    log_level: str = "INFO"
    artifacts_dir: Path = PROJECT_ROOT / "artifacts"
    knowledge_dir: Path = PROJECT_ROOT / "data" / "knowledge"
    db_path: Path = PROJECT_ROOT / "artifacts" / "nova_sync.db"
    checkpoint_db_path: Path = PROJECT_ROOT / "artifacts" / "nova_checkpoints.db"
    sandbox_db_path: Path = PROJECT_ROOT / "artifacts" / "sandbox_apps.db"

    llm_provider: str = "deterministic_router"
    openai_api_key: str = ""
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    postgres_dsn: str = "postgresql://nova:nova@localhost:5432/nova_sync"
    redis_url: str = "redis://localhost:6379/0"
    temporal_host: str = "localhost:7233"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    s = Settings()
    s.artifacts_dir.mkdir(parents=True, exist_ok=True)
    return s
