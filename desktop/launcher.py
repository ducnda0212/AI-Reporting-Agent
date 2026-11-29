"""Desktop launcher: FastAPI (uvicorn, background thread) + PyWebView window (Edge WebView2).

Absolute imports only: PyInstaller runs this file as __main__.
"""
import base64
import ctypes
import hashlib
import http.client
import json
import logging
import os
import socket
import sys
import threading
import time
from pathlib import Path, PureWindowsPath

from server.app.core.paths import app_dir, frontend_dist_dir, is_frozen

try:  # optional: dev .venv (Python 3.14) runs the tests without pywebview
    import webview
except ImportError:
    webview = None

WINDOW_TITLE = "PMO Reporting"
DEFAULT_PORT = 18765
ERROR_ALREADY_EXISTS = 183
MB_ICONERROR, MB_ICONINFORMATION = 0x10, 0x40
LOG_MAX_BYTES = 5 * 1024 * 1024

log = logging.getLogger("desktop.launcher")


def mutex_name_for_dir(directory: Path) -> str:
    digest = hashlib.sha256(str(directory.resolve()).lower().encode()).hexdigest()[:12]
    return f"Local\\AIReportingAgent_{digest}"


def acquire_instance_mutex(directory: Path, kernel32=None) -> int | None:
    """Handle when this is the only instance for APP_DIR; None when another one already holds it."""
    # use_last_error: ctypes keeps GetLastError from being clobbered between the two calls
    kernel32 = kernel32 or ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.CreateMutexW(None, False, mutex_name_for_dir(directory))
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        return None
    return handle  # 0 (creation failed) still lets the app start, just without the lock


def focus_existing_window(title: str = WINDOW_TITLE, user32=None) -> bool:
    try:
        user32 = user32 or ctypes.windll.user32
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return False
        if user32.IsIconic(hwnd):  # restore only when minimized, so a maximized window stays maximized
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        return bool(user32.SetForegroundWindow(hwnd))
    except Exception:
        return False


_WEBVIEW2_KEY = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def webview2_installed(winreg=None) -> bool:
    """WebView2 Runtime registry check. Needed because pywebview silently falls back to MSHTML/IE when it is missing."""
    if winreg is None:
        try:
            import winreg
        except ImportError:  # non-Windows
            return False
    for root, sub in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + _WEBVIEW2_KEY),
                      (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + _WEBVIEW2_KEY),
                      (winreg.HKEY_CURRENT_USER, "SOFTWARE\\" + _WEBVIEW2_KEY)):
        try:
            with winreg.OpenKey(root, sub) as key:
                pv = winreg.QueryValueEx(key, "pv")[0]
        except OSError:
            continue
        if pv and pv != "0.0.0.0":
            return True
    return False


def _message_box(text: str, flags: int = MB_ICONERROR) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(None, text, WINDOW_TITLE, flags)
    except Exception:  # non-Windows / no user32: the log is all we have
        log.error(text)


def configure_headless_logging(log_dir: Path) -> dict:
    """Point None stdout/stderr (PyInstaller console=False) at log_dir/app.log; return a uvicorn log_config.

    The config only uses logging.Formatter + FileHandler, so nothing ever calls stream.isatty().
    """
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "app.log"
    try:  # cap: rotate once at startup (before any handle is open, so Windows allows the rename)
        if log_file.exists() and log_file.stat().st_size > LOG_MAX_BYTES:
            os.replace(log_file, log_file.with_name("app.log.1"))
    except OSError:
        pass
    if sys.stdout is None or sys.stderr is None:
        stream = open(log_file, "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream
    fmt = {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}
    return {
        "version": 1,
        "disable_existing_loggers": False,
        # uvicorn writes use_colors into formatters "default"/"access", so both names must exist
        "formatters": {"default": dict(fmt), "access": dict(fmt)},
        "handlers": {"file": {"class": "logging.FileHandler", "filename": str(log_file),
                              "encoding": "utf-8", "formatter": "default"}},
        # reset uvicorn loggers to propagate into root, even if something configured them earlier
        "loggers": {"uvicorn": {"handlers": [], "propagate": True},
                    "uvicorn.access": {"handlers": [], "propagate": True}},
        "root": {"handlers": ["file"], "level": "INFO"},
    }


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def pick_port(preferred: int | None = None) -> int:
    """preferred / PORT env / 18765, then 18766..18785, else an OS-assigned free port (stable origin keeps localStorage)."""
    first = preferred or int(os.environ.get("PORT") or DEFAULT_PORT)
    for port in (first, *range(DEFAULT_PORT + 1, DEFAULT_PORT + 21)):
        if _port_free(port):
            return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _get(port: int, path: str, timeout: float = 2.0) -> tuple[int, str, bytes]:
    # http.client, not urllib: urllib honours system/env proxies, which may not bypass 127.0.0.1
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        return resp.status, resp.getheader("Content-Type", ""), resp.read()
    finally:
        conn.close()


def wait_for_health(port: int, timeout_s: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            status, _, body = _get(port, "/health")
            if status == 200 and json.loads(body) == {"status": "ok"}:
                return True
        except (OSError, ValueError):
            pass
        time.sleep(0.2)
    return False


class DesktopApi:
    """Exposed to JS as window.pywebview.api. `_window` is private so pywebview does not expose it."""

    def __init__(self, window):
        self._window = window

    def save_excel(self, file_name: str, b64_data: str) -> dict:
        try:
            data = base64.b64decode(b64_data, validate=True)
            default_name = PureWindowsPath(file_name or "").name or "report.xlsx"  # drop ../ and C:\ parts
            file_dialog = getattr(webview, "FileDialog", None)
            dialog_type = file_dialog.SAVE if file_dialog else getattr(webview, "SAVE_DIALOG", 30)
            chosen = self._window.create_file_dialog(
                dialog_type, save_filename=default_name, file_types=("Excel (*.xlsx)",))
            if isinstance(chosen, (tuple, list)):
                chosen = chosen[0] if chosen else None
            if not chosen:
                return {"saved": False, "cancelled": True}
            Path(chosen).write_bytes(data)
            return {"saved": True, "path": str(chosen)}
        except Exception as e:  # never raise through the JS bridge
            log.exception("save_excel failed")
            return {"saved": False, "error": str(e) or e.__class__.__name__}


def start_server(directory: Path, log_config: dict):
    """Load APP_DIR/.env, then import the app (import-time DB/seed work reads that env). Returns (server, thread, port)."""
    from dotenv import load_dotenv
    import uvicorn

    load_dotenv(directory / ".env")
    from server.app.main import app

    port = pick_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_config=log_config, use_colors=False,
                            timeout_graceful_shutdown=5)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="uvicorn", daemon=True)
    thread.start()
    return server, thread, port


def _stop(server, thread) -> None:
    server.should_exit = True
    thread.join(timeout=10)


def smoke_test(directory: Path) -> int:
    """Headless check for build.ps1/CI: /health ok and / serves the SPA. Exit code is the result."""
    log_file = directory / "storage" / "logs" / "app.log"
    log_config = configure_headless_logging(log_file.parent)
    try:
        server, thread, port = start_server(directory, log_config)
    except Exception as e:
        log.exception("smoke-test: server start failed")
        print(f"SMOKE FAIL: server start: {e!r} (log: {log_file})")
        return 1
    try:
        if not wait_for_health(port):
            print(f"SMOKE FAIL: /health not ok on port {port} (log: {log_file})")
            return 1
        dist = frontend_dist_dir()
        if dist.is_dir() or is_frozen():  # the exe must always ship the SPA
            status, ctype, _ = _get(port, "/", timeout=5)
            if status != 200 or "text/html" not in ctype:
                print(f"SMOKE FAIL: GET / -> {status} {ctype}")
                return 1
            print(f"SMOKE OK: /health + / on port {port}")
        else:
            print(f"SMOKE OK: /health on port {port} (skipped /: no {dist})")
        return 0
    except Exception as e:
        log.exception("smoke-test failed")
        print(f"SMOKE FAIL: {e!r}")
        return 1
    finally:
        _stop(server, thread)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    directory = app_dir()
    if "--smoke-test" in args:
        return smoke_test(directory)

    if acquire_instance_mutex(directory) is None:  # second launch: never touch logs/SQLite/WebView
        if not focus_existing_window():
            _message_box("PMO Reporting đang chạy. Hãy mở cửa sổ ứng dụng trên thanh tác vụ.", MB_ICONINFORMATION)
        return 0

    storage = directory / "storage"
    log_file = storage / "logs" / "app.log"
    log_config = configure_headless_logging(log_file.parent)
    if webview is None:
        _message_box("Thiếu thư viện pywebview, không mở được cửa sổ ứng dụng.")
        return 1
    webview2_msg = ("Không mở được cửa sổ ứng dụng. Máy có thể đang thiếu Microsoft Edge WebView2 Runtime.\n\n"
                    "Hãy tải và cài đặt tại: https://developer.microsoft.com/microsoft-edge/webview2/\n"
                    f"rồi mở lại ứng dụng.\n\nChi tiết lỗi: {log_file}")
    if not webview2_installed():
        log.error("WebView2 Runtime not found in registry")
        _message_box(webview2_msg)
        return 1

    server_fail_msg = f"Không khởi động được máy chủ nội bộ của PMO Reporting.\n\nChi tiết lỗi xem tại:\n{log_file}"
    try:
        server, thread, port = start_server(directory, log_config)
    except Exception:
        log.exception("server start failed")
        _message_box(server_fail_msg)
        return 1
    if not wait_for_health(port):
        log.error("health check failed on port %s", port)
        _stop(server, thread)
        _message_box(server_fail_msg)
        return 1

    webview.settings["ALLOW_DOWNLOADS"] = True
    api = DesktopApi(None)
    window = webview.create_window(WINDOW_TITLE, f"http://127.0.0.1:{port}/", js_api=api,
                                   width=1360, height=860, min_size=(1024, 680))
    api._window = window
    window.events.closed += lambda: setattr(server, "should_exit", True)
    try:
        webview.start(gui="edgechromium", private_mode=False, storage_path=str(storage / "webview"))
    except Exception:
        log.exception("webview start failed")
        _message_box(webview2_msg)  # backstop if the registry check passed but WebView2 still fails
        return 1
    finally:
        _stop(server, thread)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
