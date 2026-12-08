"""Start the app: ``python -m helpmeai`` (or ``helpmeai`` once installed).

Use ``--browser`` to open it in your web browser instead of its own window,
which is handy for debugging.

When started without a console (``pythonw``, as ``Start Help Me AI.bat``
does), output goes to ``logs\\helpmeai.log`` in the app data folder so errors
can still be found.
"""

from __future__ import annotations

import argparse
import os
import sys

APP_USER_MODEL_ID = "HelpMeAI.Desktop"


def _route_output_to_log() -> None:
    """With pythonw there is no console; send output to a log file instead."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    from .config import app_data_dir

    log_dir = app_data_dir() / "logs"
    log_dir.mkdir(exist_ok=True)
    stream = open(log_dir / "helpmeai.log", "a", encoding="utf-8", buffering=1)  # app data only
    sys.stdout = sys.stdout or stream
    sys.stderr = sys.stderr or stream


def _set_windows_app_id() -> None:
    """Give the app its own taskbar button and icon on Windows."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except (AttributeError, OSError):
        pass


def main() -> None:
    parser = argparse.ArgumentParser(prog="helpmeai", description="Help Me AI desktop app")
    parser.add_argument("--browser", action="store_true",
                        help="open in the web browser instead of a desktop window")
    args, _ = parser.parse_known_args()

    _route_output_to_log()
    _set_windows_app_id()
    from .ui.app import run_app
    run_app(native=not args.browser)


if __name__ in {"__main__", "__mp_main__"}:
    main()
