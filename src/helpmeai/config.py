"""Where the app keeps its own data.

The app never writes inside the folders you ask it to watch. Everything it
stores (the database, settings, logs) lives in one app data folder:

* Windows: ``%APPDATA%\\HelpMeAI``
* macOS / Linux: ``~/.helpmeai``

Set the ``HELPMEAI_HOME`` environment variable to use a different folder,
for example while testing.
"""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "HelpMeAI"


def app_data_dir() -> Path:
    """Return the app data folder, creating it if needed."""
    override = os.environ.get("HELPMEAI_HOME")
    if override:
        base = Path(override)
    elif os.name == "nt" and os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"]) / APP_NAME
    else:
        base = Path.home() / ".helpmeai"
    base.mkdir(parents=True, exist_ok=True)
    return base


def database_path() -> Path:
    """Return the path of the SQLite database file."""
    return app_data_dir() / "helpmeai.db"
