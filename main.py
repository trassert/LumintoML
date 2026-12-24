"""Minecraft launcher — GTK4 / libadwaita frontend."""

from __future__ import annotations

import os
import sys
import threading
import traceback
from pathlib import Path

from modules import config

_crash_file: Path | None = None


def _crash_path() -> Path:
    """Return the crash log path in the user data directory."""
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return base / config.cfg.app.name / config.cfg.files.crash_log


def _show_error(path: Path) -> None:
    """Show the crash log path on Windows without requiring a console."""
    if sys.platform != "win32":
        return
    import ctypes

    ctypes.windll.user32.MessageBoxW(None, str(path), config.cfg.app.name, 0x10)


def _report(exc_type, exc, tb) -> None:
    """Write an unexpected exception to a log and notify the user."""
    global _crash_file
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    path = _crash_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        _crash_file = path
    except OSError:
        path = Path.home() / config.cfg.files.crash_log
        try:
            path.write_text(text, encoding="utf-8")
            _crash_file = path
        except OSError:
            pass
    if sys.stderr is not None:
        sys.stderr.write(text)
    _show_error(_crash_file or path)


def _thread_report(args) -> None:
    """Report unhandled exceptions from worker threads."""
    _report(args.exc_type, args.exc_value, args.exc_traceback)


def _run() -> None:
    """Install crash reporting and run the GTK application."""
    from modules.window import LauncherApp

    sys.excepthook = _report
    threading.excepthook = _thread_report
    LauncherApp(application_id=config.cfg.app.id).run()


if __name__ == "__main__":
    _run()
