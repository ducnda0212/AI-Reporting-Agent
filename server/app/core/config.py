from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

from server.app.core.paths import (
    default_fixtures_dir, default_storage_dir, ensure_runtime_dirs, env_file_path, resolve_app_relative,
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
        # a relative path in .env means "next to the exe", not "wherever the app was started from"
        for name in ("STORAGE_DIR", "FIXTURES_DIR", "TEMPLATES_DIR", "UPLOADS_DIR", "EXPORTS_DIR"):
            setattr(self, name, resolve_app_relative(getattr(self, name)))
        s = Path(self.STORAGE_DIR)
        if not self.FIXTURES_DIR:
            self.FIXTURES_DIR = str(default_fixtures_dir()) if self.STORAGE_DIR == str(default_storage_dir()) else str(s / "fixtures")
        self.TEMPLATES_DIR = self.TEMPLATES_DIR or str(s / "templates")
        self.UPLOADS_DIR = self.UPLOADS_DIR or str(s / "uploads")
        self.EXPORTS_DIR = self.EXPORTS_DIR or str(s / "exports")
        # URL.create escapes ?, %, # and spaces of the install path, which a plain f-string would let truncate the path
        self.DATABASE_URL = self.DATABASE_URL or URL.create("sqlite", database=(s / "pmo_reporting.db").as_posix()).render_as_string(hide_password=False)
        ensure_runtime_dirs(s, Path(self.UPLOADS_DIR), Path(self.EXPORTS_DIR), Path(self.TEMPLATES_DIR))
        return self


settings = Settings()
