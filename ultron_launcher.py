"""Desktop entry point: run the local service and open ULTRON in a native window."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

# PyInstaller's windowed bootloader can leave console streams unset. Uvicorn's
# logging formatter expects them to exist, so provide silent streams before any
# application imports can initialize logging.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

import uvicorn

from backend import config
from backend.main import app, get_desktop_heartbeat


def _message(title: str, message: str) -> None:
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)
        return

    for cmd in (
        ["zenity", "--info", "--title", title, "--text", message],
        ["kdialog", "--msgbox", message, "--title", title],
        ["notify-send", title, message],
    ):
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, check=False)
                return
            except OSError:
                pass
    print(f"{title}: {message}", file=sys.stderr)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_socket:
        server_socket.bind(("127.0.0.1", 0))
        return int(server_socket.getsockname()[1])


def _find_browser() -> str | None:
    if os.name == "nt":
        environment = os.environ
        candidates = [
            Path(environment.get("PROGRAMFILES(X86)", "")) / "Microsoft/Edge/Application/msedge.exe",
            Path(environment.get("PROGRAMFILES", "")) / "Microsoft/Edge/Application/msedge.exe",
            Path(environment.get("LOCALAPPDATA", "")) / "Microsoft/Edge/Application/msedge.exe",
            Path(environment.get("PROGRAMFILES", "")) / "Google/Chrome/Application/chrome.exe",
            Path(environment.get("PROGRAMFILES(X86)", "")) / "Google/Chrome/Application/chrome.exe",
            Path(environment.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        ]
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
        return None

    for binary in (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "microsoft-edge",
        "brave-browser",
    ):
        found = shutil.which(binary)
        if found:
            return found
    return None


def _can_use_pywebview() -> bool:
    try:
        import webview  # noqa: F401
    except Exception:
        return False

    if sys.platform.startswith("linux"):
        try:
            import gi

            for ver in ("4.1", "4.0"):
                try:
                    gi.require_version("WebKit2", ver)
                    return True
                except ValueError:
                    continue
            return False
        except Exception:
            return False
    return True


def _launch_browser_fallback(url: str, server_thread: threading.Thread) -> int:
    browser = _find_browser()
    browser_profile = config.DATA_DIR / "browser-profile"
    browser_profile.mkdir(parents=True, exist_ok=True)

    if sys.platform.startswith("linux"):
        print(
            "ULTRON: Native WebKitGTK not found (install python3-gi and gir1.2-webkit2-4.1). "
            f"Opening in browser: {url}",
            file=sys.stderr,
        )

    if browser:
        try:
            subprocess.Popen(
                [
                    browser,
                    f"--app={url}",
                    f"--user-data-dir={browser_profile}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-background-mode",
                ],
                close_fds=True,
            )
        except OSError:
            if not webbrowser.open(url):
                _message("ULTRON", f"Open {url} in your browser.")
                return 1
    elif not webbrowser.open(url):
        _message("ULTRON", f"Open {url} in your browser.")
        return 1

    first_heartbeat_deadline = time.monotonic() + 60
    while server_thread.is_alive():
        now = time.monotonic()
        last_heartbeat = get_desktop_heartbeat()
        if last_heartbeat:
            if now - last_heartbeat > 150:
                return 0
        elif now > first_heartbeat_deadline:
            _message("ULTRON", "The ULTRON window could not connect to its local service.")
            return 1
        time.sleep(0.25)
    return 1


def main() -> int:
    config.HOST = "127.0.0.1"
    config.PORT = _find_free_port()
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=config.HOST,
            port=config.PORT,
            log_level="error",
            log_config=None,
            access_log=False,
        )
    )
    server_thread = threading.Thread(target=server.run, name="ultron-api", daemon=True)
    server_thread.start()

    try:
        deadline = time.monotonic() + 20
        while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.1)
        if not server.started:
            _message("ULTRON", "The ULTRON service could not start. Restart the app and try again.")
            return 1

        url = f"http://127.0.0.1:{config.PORT}"
        if _can_use_pywebview():
            try:
                import webview

                webview.create_window(
                    "ULTRON",
                    url,
                    width=1366,
                    height=840,
                    min_size=(1024, 680),
                    background_color="#050609",
                )
                webview.start()
                return 0
            except Exception:
                pass

        return _launch_browser_fallback(url, server_thread)
    finally:
        server.should_exit = True
        server_thread.join(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
