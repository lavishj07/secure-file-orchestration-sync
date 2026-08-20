from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    log_json: bool = False

    server_host: str = "127.0.0.1"
    server_port: int = 8443
    public_base_url: str = "https://127.0.0.1:8443"

    database_url: str = "sqlite+aiosqlite:///./data/sfos.db"

    encryption_key: str = ""

    tls_cert: Path = Path("./certs/dev-cert.pem")
    tls_key: Path = Path("./certs/dev-key.pem")
    tls_enabled: bool = True
    allow_insecure_http: bool = False

    session_timeout_minutes: int = 60
    refresh_idle_minutes: int = 30
    login_attempt_threshold: int = 5
    lockout_minutes: int = 15

    max_file_size: int = 100 * 1024 * 1024
    max_storage_per_user: int = 1024 * 1024 * 1024
    max_concurrent_transfers: int = 4
    chunk_size: int = 1024 * 1024
    max_filename_length: int = 255
    max_path_depth: int = 16
    max_files_per_user: int = 10_000

    rate_limit_login: int = 5
    rate_limit_api: int = 120
    rate_limit_upload_init: int = 30
    rate_limit_download: int = 60
    rate_limit_ws: int = 8

    registration_enabled: bool = True

    data_dir: Path = Path("./data")
    blob_dir: Path = Path("./data/blobs")
    staging_dir: Path = Path("./data/staging")
    log_dir: Path = Path("./logs")

    version_retention: int = 20

    @field_validator("encryption_key")
    @classmethod
    def _strip_key(cls, value: str) -> str:
        return value.strip()

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.blob_dir, self.staging_dir, self.log_dir, Path("certs")):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
