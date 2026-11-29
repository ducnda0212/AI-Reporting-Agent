"""Đường dẫn runtime: dev (chạy từ source) và frozen (PyInstaller exe). Mọi hàm đọc sys.frozen lúc gọi."""
import shutil
import sys
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[2]  # server/


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    return Path(sys.executable).resolve().parent if is_frozen() else SERVER_DIR


def bundle_dir() -> Path:
    return Path(sys._MEIPASS) if is_frozen() else SERVER_DIR


def env_file_path() -> Path:
    return app_dir() / ".env"


def default_storage_dir() -> Path:
    return app_dir() / "storage"


def default_fixtures_dir() -> Path:
    user = default_storage_dir() / "fixtures"
    return user if (user.exists() or not is_frozen()) else bundle_dir() / "fixtures"


def frontend_dist_dir() -> Path:
    return bundle_dir() / "client_dist" if is_frozen() else SERVER_DIR.parent / "client" / "dist"


def resolve_app_relative(value: str) -> str:
    if not value or Path(value).is_absolute():
        return value
    return str(app_dir() / value)


def ensure_runtime_dirs(storage_dir: Path, uploads_dir: Path, exports_dir: Path, templates_dir: Path) -> None:
    for d in (storage_dir, uploads_dir, exports_dir, templates_dir):
        d.mkdir(parents=True, exist_ok=True)


def seed_templates(target_dir: Path | None = None, source_dir: Path | None = None) -> list[Path]:
    """Chép các *.xlsx còn thiếu vào target_dir; không bao giờ ghi đè file đã có."""
    target_dir = target_dir or default_storage_dir() / "templates"
    source_dir = source_dir or bundle_dir() / "templates"
    if not source_dir.is_dir():
        return []
    target_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for src in sorted(source_dir.glob("*.xlsx")):
        dst = target_dir / src.name
        if not dst.exists():
            shutil.copy2(src, dst)
            copied.append(dst)
    return copied
