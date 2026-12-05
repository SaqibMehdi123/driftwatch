"""Application settings. 12-factor: everything comes from the environment.

All values are overridable via env vars prefixed with ``DW_``
(e.g. ``DW_DATABASE_URL``, ``DW_SANDBOX_BACKEND``).
"""

from __future__ import annotations

import os
import tempfile

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_DB_DIR = os.path.join(tempfile.gettempdir(), "driftwatch")
os.makedirs(_DEFAULT_DB_DIR, exist_ok=True)


class Settings(BaseSettings):
    """Runtime configuration. Every field maps to ``DW_<FIELD>``."""

    model_config = SettingsConfigDict(env_prefix="DW_", env_file=".env", extra="ignore")

    # ---- environment -------------------------------------------------------
    env: str = "local"  # local | staging | production
    log_level: str = "INFO"
    secret_key: SecretStr = SecretStr("dev-only-secret-change-me")

    # ---- storage -----------------------------------------------------------
    # SQLite (default, dev/test) or Postgres in production:
    #   postgresql+asyncpg://user:pass@host:5432/driftwatch
    database_url: str = f"sqlite+aiosqlite:///{_DEFAULT_DB_DIR}/driftwatch.db"
    db_pool_size: int = 10
    db_max_overflow: int = 20

    # ---- M3 execution fabric ----------------------------------------------
    sandbox_backend: str = "local"  # local | docker
    model_backend: str = "mock"  # mock | anthropic | openai
    default_model_id: str = "claude-4-6"
    default_provider: str = "anthropic"
    # Deterministic drift simulation for the mock backend: comma-separated
    # model ids that behave degraded (e.g. "claude-4-7"). Tests and demos use
    # this to drive the full pipeline through the real worker path.
    mock_degraded_models: str = ""
    run_concurrency: int = 16  # parallel case executions per run
    case_timeout_s: float = 30.0

    # ---- M4 watch ----------------------------------------------------------
    feed_backend: str = "static"  # static | http
    feed_interval_s: float = 300.0
    default_sla_hours: float = 48.0

    # ---- M5 drift engine ---------------------------------------------------
    major_drop_points: float = 10.0
    minor_drop_points: float = 5.0
    significance_level: float = 0.05
    canary_fraction: float = 0.30
    min_cases_for_ztest: int = 5

    # ---- queue / worker ----------------------------------------------------
    worker_id: str = "worker-1"
    worker_poll_interval_s: float = 0.25
    job_max_attempts: int = 5
    job_backoff_base_s: float = 1.0
    queue_claim_limit: int = 1

    # ---- M7 control plane --------------------------------------------------
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    admin_api_key: SecretStr = SecretStr("dev-admin-key")
    rate_limit_per_minute: int = 240
    rate_limit_write_per_minute: int = 60
    pagination_max_limit: int = 200
    pagination_default_limit: int = 50
    # console account passwords (PBKDF2 rounds); tests lower this via env
    password_iterations: int = 240_000
    # per-IP fixed window for public auth endpoints (register/login)
    auth_rate_limit_per_minute: int = 20
    min_password_length: int = 8

    extra: dict[str, str] = Field(default_factory=dict)

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def safe_dict(self) -> dict:
        """Settings for logs: secrets masked."""
        data = self.model_dump()
        for k in ("secret_key", "admin_api_key"):
            data[k] = "***"
        data["database_url"] = self.database_url.split("@")[-1]  # strip credentials
        return data


_settings: Settings | None = None


def get_settings() -> Settings:
    """Process-wide cached settings (test harness overrides with a fresh object)."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings() -> None:
    """Force re-read of env (used by tests and CLI subcommands)."""
    global _settings
    _settings = None
