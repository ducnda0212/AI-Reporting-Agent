from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from server.app.core.paths import (
    SERVER_DIR, default_fixtures_dir, default_storage_dir, ensure_runtime_dirs, env_file_path,
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=env_file_path(), extra="ignore")

    STORAGE_DIR: str = Field(default_factory=lambda: str(default_storage_dir()))
    FIXTURES_DIR: str = ""
    TEMPLATES_DIR: str = ""
    UPLOADS_DIR: str = ""
    EXPORTS_DIR: str = ""
    DATABASE_URL: str = ""
    DEFAULT_CYCLE_ID: str = ""  # empty = follow today; set to pin a cycle
    AI_SERVICE_URL: str = "http://localhost:8001/api/v1"
    MAX_UPLOAD_MB: int = 50

    @model_validator(mode="after")
    def _derive_paths(self):
        s = Path(self.STORAGE_DIR)
        if not self.FIXTURES_DIR:
            self.FIXTURES_DIR = str(default_fixtures_dir()) if self.STORAGE_DIR == str(default_storage_dir()) else str(s / "fixtures")
        self.TEMPLATES_DIR = self.TEMPLATES_DIR or str(s / "templates")
        self.UPLOADS_DIR = self.UPLOADS_DIR or str(s / "uploads")
        self.EXPORTS_DIR = self.EXPORTS_DIR or str(s / "exports")
        self.DATABASE_URL = self.DATABASE_URL or f"sqlite:///{(s / 'pmo_reporting.db').as_posix()}"
        ensure_runtime_dirs(s, Path(self.UPLOADS_DIR), Path(self.EXPORTS_DIR), Path(self.TEMPLATES_DIR))
        return self


settings = Settings()
