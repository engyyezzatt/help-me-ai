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


# ---- user settings --------------------------------------------------------------

import json  # noqa: E402  (kept next to the settings code it serves)
from dataclasses import asdict, dataclass  # noqa: E402

DEFAULT_MODEL = "claude-opus-5-5"


@dataclass
class Settings:
    """Settings the user can change in the app.

    ``provider`` chooses how the app reaches Claude:

    * ``"subscription"`` (default): your Claude subscription, through the
      Claude Code sign-in (see ``assistant/subscription.py``).
    * ``"api_key"``: the Claude API with ``api_key``. If that is empty the
      Anthropic SDK uses ``ANTHROPIC_API_KEY`` or an ``ant auth login`` sign-in.
    """

    provider: str = "subscription"  # subscription | api_key
    api_key: str = ""
    model: str = DEFAULT_MODEL
    effort: str = "medium"  # low | medium | high | xhigh | max
    theme: str = "light"  # light | dark


def settings_path() -> Path:
    return app_data_dir() / "settings.json"


def load_settings() -> Settings:
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    known = {k: v for k, v in data.items() if k in Settings.__dataclass_fields__}
    return Settings(**known)


def save_settings(settings: Settings) -> None:
    settings_path().write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
