from pathlib import Path
import sys
from server.app.ai.settings import load as load_ai_settings
from server.app.core import paths


def test_dev_paths_match_server_dir(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert not paths.is_frozen()
    assert paths.app_dir() == paths.SERVER_DIR
    assert paths.env_file_path() == paths.SERVER_DIR / ".env"
    assert paths.frontend_dist_dir() == paths.SERVER_DIR.parent / "client" / "dist"


def test_frozen_paths_ignore_cwd_and_seed_without_overwrite(tmp_path, monkeypatch):
    exe_dir = tmp_path / "dist_app"
    bundle = exe_dir / "_internal"
    other_cwd = tmp_path / "desktop_shortcut"
    (bundle / "templates").mkdir(parents=True)
    (bundle / "fixtures").mkdir(parents=True)
    (bundle / "client_dist").mkdir(parents=True)
    other_cwd.mkdir()
    (bundle / "templates" / "report_template.xlsx").write_bytes(b"MASTER")
    (bundle / "templates" / "extra.xlsx").write_bytes(b"EXTRA")

    monkeypatch.chdir(other_cwd)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "AI-Reporting-Agent.exe"))

    assert paths.is_frozen()
    assert paths.app_dir() == exe_dir.resolve()
    assert paths.env_file_path() == exe_dir.resolve() / ".env"
    assert paths.default_storage_dir() == exe_dir.resolve() / "storage"
    assert paths.default_fixtures_dir() == bundle / "fixtures"
    assert paths.frontend_dist_dir() == bundle / "client_dist"
    assert Path(paths.resolve_app_relative("storage/embed_cache.db")) == exe_dir.resolve() / "storage" / "embed_cache.db"

    tpl_dir = exe_dir / "storage" / "templates"
    paths.ensure_runtime_dirs(exe_dir / "storage", exe_dir / "storage" / "uploads", exe_dir / "storage" / "exports", tpl_dir)
    assert (exe_dir / "storage" / "uploads").is_dir()
    assert (exe_dir / "storage" / "exports").is_dir()

    (tpl_dir / "report_template.xlsx").write_bytes(b"CUSTOM")
    seeded = paths.seed_templates(tpl_dir, bundle / "templates")
    assert (tpl_dir / "report_template.xlsx").read_bytes() == b"CUSTOM"
    assert (tpl_dir / "extra.xlsx").read_bytes() == b"EXTRA"
    assert tpl_dir / "extra.xlsx" in seeded


def test_release_env_defaults_to_mock_without_problems():
    env_path = Path(__file__).resolve().parents[2] / "desktop" / ".env.release"
    parsed = {}
    for line in env_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, _, v = s.partition("=")
            parsed[k.strip()] = v.strip()
    s = load_ai_settings(parsed)
    assert s.mode == "mock"
    assert s.problems() == []


def test_sqlite_parent_dir_created_before_engine(tmp_path):
    import importlib
    import server.app.core.database as database
    db = tmp_path / "missing" / "x.db"
    assert database.ensure_sqlite_dir(f"sqlite:///{db.as_posix()}") is None
    assert db.parent.is_dir()
    database.ensure_sqlite_dir("sqlite:///:memory:")  # no-op, must not raise
    database.ensure_sqlite_dir("postgresql://h/db")


def test_settings_creates_storage_dirs(tmp_path):
    from server.app.core.config import Settings
    s = Settings(STORAGE_DIR=str(tmp_path / "st"), _env_file=None)
    assert Path(s.UPLOADS_DIR).is_dir() and Path(s.EXPORTS_DIR).is_dir() and Path(s.TEMPLATES_DIR).is_dir()
    assert s.FIXTURES_DIR == str(tmp_path / "st" / "fixtures")


def test_database_url_survives_special_characters_in_the_install_path(tmp_path):
    from sqlalchemy.engine import make_url
    from server.app.core.config import Settings
    odd = tmp_path / "My Apps #1 100%"
    s = Settings(STORAGE_DIR=str(odd), DATABASE_URL="", _env_file=None)
    assert make_url(s.DATABASE_URL).database == (odd / "pmo_reporting.db").as_posix()
    import server.app.core.database as database
    database.ensure_sqlite_dir(s.DATABASE_URL)
    assert odd.is_dir()


def test_relative_storage_paths_resolve_against_the_app_dir(tmp_path, monkeypatch):
    from server.app.core import paths
    from server.app.core.config import Settings
    monkeypatch.setattr(paths, "app_dir", lambda: tmp_path)
    monkeypatch.setattr("server.app.core.config.resolve_app_relative", paths.resolve_app_relative)
    s = Settings(STORAGE_DIR="data", UPLOADS_DIR="up", EXPORTS_DIR="", TEMPLATES_DIR="", FIXTURES_DIR="", _env_file=None)
    assert Path(s.STORAGE_DIR) == tmp_path / "data" and Path(s.UPLOADS_DIR) == tmp_path / "up"
    assert Path(s.EXPORTS_DIR) == tmp_path / "data" / "exports"


def test_sqlite_engine_uses_wal_and_busy_timeout():
    from server.app.core.database import engine
    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert conn.exec_driver_sql("PRAGMA busy_timeout").scalar() == 5000


def test_cors_origins_never_contain_none(monkeypatch):
    from fastapi.middleware.cors import CORSMiddleware
    from server.app.main import app
    cors = next(m for m in app.user_middleware if m.cls is CORSMiddleware)
    assert all(isinstance(o, str) and o for o in cors.kwargs["allow_origins"])


def test_index_html_has_no_external_font_so_the_app_loads_offline():
    html = (Path(__file__).resolve().parents[2] / "client" / "index.html").read_text(encoding="utf-8")
    assert "fonts.googleapis.com" not in html and "fonts.gstatic.com" not in html


def test_pyinstaller_spec_does_not_bundle_repo_fixtures():
    spec = (Path(__file__).resolve().parents[2] / "desktop" / "ai_reporting.spec").read_text(encoding="utf-8")
    assert "'fixtures'" not in spec
