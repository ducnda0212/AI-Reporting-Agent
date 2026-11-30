import base64
import logging
from pathlib import Path
import sys
from unittest.mock import MagicMock

from desktop import launcher


def test_mutex_name_is_stable_per_app_dir(tmp_path):
    a = tmp_path / "AppA"
    b = tmp_path / "AppB"
    assert launcher.mutex_name_for_dir(a) == launcher.mutex_name_for_dir(Path(str(a).lower()))
    assert launcher.mutex_name_for_dir(a) != launcher.mutex_name_for_dir(b)


def test_second_instance_exits_without_touching_logs(tmp_path, monkeypatch):
    fake_k32 = MagicMock()
    fake_k32.CreateMutexW.return_value = 42
    fake_k32.GetLastError.return_value = 183  # ERROR_ALREADY_EXISTS
    assert launcher.acquire_instance_mutex(tmp_path, kernel32=fake_k32) is None

    called_logs = []
    monkeypatch.setattr(launcher, "app_dir", lambda: tmp_path)
    monkeypatch.setattr(launcher, "acquire_instance_mutex", lambda d: None)
    monkeypatch.setattr(launcher, "focus_existing_window", lambda *a, **kw: True)
    monkeypatch.setattr(launcher, "configure_headless_logging", lambda d: called_logs.append(d) or {})
    assert launcher.main([]) == 0
    assert called_logs == []


def test_first_instance_gets_mutex_handle(tmp_path):
    fake_k32 = MagicMock()
    fake_k32.CreateMutexW.return_value = 42
    fake_k32.GetLastError.return_value = 0
    assert launcher.acquire_instance_mutex(tmp_path, kernel32=fake_k32) == 42


def test_headless_logging_handles_none_streams(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    cfg = launcher.configure_headless_logging(tmp_path / "logs")
    assert sys.stdout is not None and sys.stderr is not None
    assert (tmp_path / "logs" / "app.log").parent.is_dir()
    assert cfg["version"] == 1 and "handlers" in cfg


def test_uvicorn_accepts_headless_log_config_without_streams(tmp_path, monkeypatch):
    import uvicorn

    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    cfg = launcher.configure_headless_logging(tmp_path / "logs")
    sys.stdout = sys.stderr = None  # uvicorn must not touch the streams (None.isatty() would crash)
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    try:
        uvicorn.Config(app=lambda *a: None, log_config=cfg, use_colors=False)
        logging.getLogger("uvicorn.error").info("headless-probe")
        for h in root.handlers:
            h.flush()
        assert "headless-probe" in (tmp_path / "logs" / "app.log").read_text(encoding="utf-8")
    finally:
        for h in root.handlers:
            if h not in saved_handlers:
                h.close()
        root.handlers[:] = saved_handlers
        root.setLevel(saved_level)


def test_pick_port_falls_back_when_preferred_busy(monkeypatch):
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    busy_port = sock.getsockname()[1]
    sock.listen(1)
    try:
        chosen = launcher.pick_port(preferred=busy_port)
        assert chosen != busy_port and chosen > 0
    finally:
        sock.close()


def test_desktop_api_save_excel_writes_and_cancels(tmp_path):
    out_file = tmp_path / "bao-cao.xlsx"
    payload = base64.b64encode(b"PK_EXCEL_BYTES").decode("ascii")

    win_cancel = MagicMock()
    win_cancel.create_file_dialog.return_value = None
    assert launcher.DesktopApi(win_cancel).save_excel("report.xlsx", payload) == {"saved": False, "cancelled": True}

    win_ok = MagicMock()
    win_ok.create_file_dialog.return_value = (str(out_file),)
    res = launcher.DesktopApi(win_ok).save_excel("../report.xlsx", payload)
    assert res == {"saved": True, "path": str(out_file)}
    assert out_file.read_bytes() == b"PK_EXCEL_BYTES"


def test_desktop_api_save_excel_strips_dirs_accepts_str_and_reports_errors(tmp_path):
    out_file = tmp_path / "x.xlsx"
    payload = base64.b64encode(b"DATA").decode("ascii")

    win = MagicMock()
    win.create_file_dialog.return_value = str(out_file)  # some backends return a plain str
    assert launcher.DesktopApi(win).save_excel("..\\..\\evil\\r.xlsx", payload) == {"saved": True, "path": str(out_file)}
    assert win.create_file_dialog.call_args.kwargs["save_filename"] == "r.xlsx"

    assert "error" in launcher.DesktopApi(win).save_excel("r.xlsx", "not base64!!")
    win.create_file_dialog.return_value = str(tmp_path / "missing-dir" / "r.xlsx")
    res = launcher.DesktopApi(win).save_excel("r.xlsx", payload)
    assert res["saved"] is False and res["error"]


def _fake_winreg(pv=None, error=None):
    reg = MagicMock()
    if error:
        reg.OpenKey.side_effect = error
    reg.QueryValueEx.return_value = (pv, 1)
    return reg


def test_webview2_installed_reads_pv_from_registry():
    assert launcher.webview2_installed(winreg=_fake_winreg(pv="131.0.2903.70")) is True
    assert launcher.webview2_installed(winreg=_fake_winreg(pv="0.0.0.0")) is False
    assert launcher.webview2_installed(winreg=_fake_winreg(pv="")) is False
    assert launcher.webview2_installed(winreg=_fake_winreg(error=FileNotFoundError())) is False
    assert launcher.webview2_installed(winreg=_fake_winreg(error=OSError())) is False


def test_gui_shows_message_and_exits_when_webview2_missing(tmp_path, monkeypatch):
    fake_webview = MagicMock()
    boxes = []
    monkeypatch.setattr(launcher, "webview", fake_webview)
    monkeypatch.setattr(launcher, "app_dir", lambda: tmp_path)
    monkeypatch.setattr(launcher, "acquire_instance_mutex", lambda d: 1)
    monkeypatch.setattr(launcher, "configure_headless_logging", lambda d: {})
    monkeypatch.setattr(launcher, "webview2_installed", lambda: False)
    monkeypatch.setattr(launcher, "_message_box", lambda text, *a: boxes.append(text))
    monkeypatch.setattr(launcher, "start_server", MagicMock(side_effect=AssertionError("server must not start")))
    assert launcher.main([]) == 1
    assert len(boxes) == 1 and "WebView2" in boxes[0]
    fake_webview.start.assert_not_called()
    fake_webview.create_window.assert_not_called()


def test_unblock_internal_files_removes_mark_of_the_web_and_never_raises(tmp_path, monkeypatch):
    import os

    internal = tmp_path / "_internal" / "sub"
    internal.mkdir(parents=True)
    dll, txt, missing = internal / "a.dll", internal / "b.txt", internal / "c.pyd"
    for f in (dll, txt, missing):
        f.write_bytes(b"x")
    try:
        for f in (dll, txt):
            Path(str(f) + ":Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3\n")
    except OSError:
        import pytest
        pytest.skip("filesystem without alternate data streams")
    launcher._unblock_internal_files(tmp_path / "_internal")
    assert not os.path.exists(str(dll) + ":Zone.Identifier")   # .dll cleared
    assert os.path.exists(str(txt) + ":Zone.Identifier")       # only .dll/.pyd/.exe are touched
    monkeypatch.setattr(os, "remove", MagicMock(side_effect=PermissionError))
    launcher._unblock_internal_files(tmp_path / "_internal")   # locked file: ignored
    launcher._unblock_internal_files(tmp_path / "does-not-exist")


def test_dotnet462_installed_needs_release_394802():
    def reg(release=None, error=None):
        r = MagicMock()
        r.HKEY_LOCAL_MACHINE = 1
        r.OpenKey.return_value.__enter__.return_value = "k"
        if error:
            r.OpenKey.side_effect = error
        r.QueryValueEx.return_value = (release, 4)
        return r
    assert launcher.dotnet462_installed(winreg=reg(394802)) is True
    assert launcher.dotnet462_installed(winreg=reg(528040)) is True
    assert launcher.dotnet462_installed(winreg=reg(394254)) is False  # 4.6.1
    assert launcher.dotnet462_installed(winreg=reg(error=FileNotFoundError())) is False


def test_webview2_installed_needs_version_86_0_622_0():
    assert launcher.webview2_installed(winreg=_fake_winreg(pv="86.0.622.0")) is True
    assert launcher.webview2_installed(winreg=_fake_winreg(pv="100.0.1.0")) is True
    assert launcher.webview2_installed(winreg=_fake_winreg(pv="85.0.564.70")) is False
    assert launcher.webview2_installed(winreg=_fake_winreg(pv="86.0.621.99")) is False
    assert launcher.webview2_installed(winreg=_fake_winreg(pv="not-a-version")) is False


def test_check_writable_dir_returns_hint_when_the_folder_is_not_writable(tmp_path, monkeypatch):
    assert launcher._check_writable_dir(tmp_path / "storage") is None
    assert (tmp_path / "storage").is_dir() and not list((tmp_path / "storage").iterdir())  # probe file removed
    (tmp_path / "blocked").write_text("a file where the folder should be")
    hint = launcher._check_writable_dir(tmp_path / "blocked")
    assert hint and "giải nén" in hint
    monkeypatch.setattr(Path, "mkdir", MagicMock(side_effect=PermissionError))
    assert launcher._check_writable_dir(tmp_path / "new") and "giải nén" in launcher._check_writable_dir(tmp_path / "new")


def test_classify_startup_error_names_the_real_cause(tmp_path):
    log = tmp_path / "app.log"
    log.write_text("l1\nl2\nboom line\n", encoding="utf-8")
    blocked = launcher._classify_startup_error(OSError("Could not load file or assembly (0x80131515)"), log)
    assert "Unblock" in blocked or "chặn" in blocked
    assert "WebView2" in launcher._classify_startup_error(Exception("WebView2 runtime not found"), log)
    other = launcher._classify_startup_error(ValueError("weird"), log)
    assert "boom line" in other and "weird" not in blocked


def test_save_excel_appends_xlsx_when_the_user_typed_a_bare_name(tmp_path):
    window = MagicMock()
    window.create_file_dialog.return_value = str(tmp_path / "bao-cao")
    res = launcher.DesktopApi(window).save_excel("x.xlsx", base64.b64encode(b"DATA").decode())
    assert res["saved"] is True and (tmp_path / "bao-cao.xlsx").read_bytes() == b"DATA"


def test_headless_logging_opens_app_log_once_and_shares_it(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    cfg = launcher.configure_headless_logging(tmp_path / "logs")
    stream = cfg["handlers"]["file"]["stream"]
    assert sys.stdout is stream and sys.stderr is stream and Path(stream.name) == tmp_path / "logs" / "app.log"
    assert cfg["handlers"]["file"]["class"] == "logging.StreamHandler"
    stream.close()


def test_mutex_handle_type_is_a_pointer_and_main_keeps_it(tmp_path, monkeypatch):
    import ctypes
    k32 = MagicMock()
    k32.CreateMutexW.return_value = 7
    k32.GetLastError.return_value = 0
    launcher.acquire_instance_mutex(tmp_path, kernel32=k32)
    assert k32.CreateMutexW.restype is ctypes.c_void_p and len(k32.CreateMutexW.argtypes) == 3


def test_main_shows_a_message_instead_of_exiting_silently_on_unexpected_errors(tmp_path, monkeypatch):
    boxes = []
    monkeypatch.setattr(launcher, "app_dir", lambda: tmp_path)
    monkeypatch.setattr(launcher, "_run", MagicMock(side_effect=RuntimeError("kaboom")))
    monkeypatch.setattr(launcher, "_message_box", lambda text, *a: boxes.append(text))
    assert launcher.main([]) == 1
    assert len(boxes) == 1


def test_start_server_dotenv_overrides_inherited_environment(tmp_path, monkeypatch):
    import dotenv
    import uvicorn

    calls = []
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: calls.append((a, k)))
    monkeypatch.setattr(uvicorn, "Server", MagicMock())
    monkeypatch.setattr(uvicorn, "Config", MagicMock())
    monkeypatch.setattr(launcher.threading, "Thread", MagicMock())
    launcher.start_server(tmp_path, {})
    assert calls and calls[0][1].get("override") is True
