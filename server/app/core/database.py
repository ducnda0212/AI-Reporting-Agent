from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from server.app.core.config import settings
from server.app.models.base import Base

def ensure_sqlite_dir(url: str) -> None:
    """Tạo thư mục chứa file SQLite trước khi mở engine."""
    parsed = make_url(url)
    if parsed.get_backend_name() == "sqlite" and parsed.database and not parsed.database.startswith(":memory:"):
        Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)


ensure_sqlite_dir(settings.DATABASE_URL)
# check_same_thread=False: FastAPI runs sync endpoints in a threadpool.
engine = create_engine(settings.DATABASE_URL, connect_args={"check_same_thread": False})
if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record) -> None:
        # WAL: readers do not block the writer; busy_timeout: a locked database waits 5 s instead of failing at once
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


__all__ = ["Base", "engine", "SessionLocal", "get_db"]
