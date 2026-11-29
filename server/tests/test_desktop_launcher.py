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
