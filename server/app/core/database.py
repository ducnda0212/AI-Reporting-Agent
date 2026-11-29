from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from server.app.core.config import settings
from server.app.models.base import Base

def ensure_sqlite_dir(url: str) -> None:
    """Tạo thư mục chứa file SQLite trước khi mở engine."""
    if url.startswith("sqlite:///"):
        db_path = url[len("sqlite:///"):].split("?")[0]
        if db_path and not db_path.startswith(":memory:"):
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)


ensure_sqlite_dir(settings.DATABASE_URL)
# check_same_thread=False: FastAPI runs sync endpoints in a threadpool.
engine = create_engine(settings.DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


__all__ = ["Base", "engine", "SessionLocal", "get_db"]
