"""Check and start the Claude sign-in from inside the app.

Runs only the Claude Code binary that ships with the app
(:func:`subscription.bundled_cli_path`), and only with two fixed commands:

* ``auth status --json``: read-only, tells us whether you're signed in.
* ``auth login --claudeai``: opens a console window and your browser so you
  can sign in with your Claude account. Nothing else is run.

Both are listed in ``ALLOWED_COMMANDS``; anything else raises PermissionError.
"""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass

from .subscription import bundled_cli_path

ALLOWED_COMMANDS = {
    ("auth", "status", "--json"),
    ("auth", "login", "--claudeai"),
}
STATUS_TIMEOUT = 20


@dataclass
class SignInStatus:
    signed_in: bool
    detail: str = ""        # e.g. "Claude Max" or why we couldn't tell
    email: str = ""
    available: bool = True  # False when Claude Code isn't installed


def _command(*args: str) -> list[str]:
    if tuple(args) not in ALLOWED_COMMANDS:
        raise PermissionError(f"Not an allowed Claude command: {' '.join(args)}")
    cli = bundled_cli_path()
    if cli is None:
        raise FileNotFoundError("Claude Code isn't installed with the app.")
    return [cli, *args]


def parse_status(text: str) -> SignInStatus:
    """Read the JSON from ``claude auth status --json``."""
    try:
        data = json.loads(text)
    except ValueError:
        return SignInStatus(False, "Couldn't read Claude's sign-in status.")
    signed_in = bool(data.get("loggedIn"))
    plan = data.get("subscriptionType") or ""
    detail = f"Claude {plan.title()}" if plan else ("Signed in" if signed_in else "Not signed in")
    return SignInStatus(signed_in, detail, data.get("email") or "")


def sign_in_status() -> SignInStatus:
    """Ask the bundled Claude Code whether you're signed in (read-only)."""
    try:
        cmd = _command("auth", "status", "--json")
    except FileNotFoundError as exc:
        return SignInStatus(False, str(exc), available=False)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=STATUS_TIMEOUT,
                              creationflags=flags)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return SignInStatus(False, f"Couldn't check sign-in: {exc}")
    return parse_status(done.stdout)


def start_sign_in() -> None:
    """Open a console window that runs the Claude sign-in (your browser opens)."""
    cmd = _command("auth", "login", "--claudeai")
    if sys.platform == "win32":
        subprocess.Popen(cmd, creationflags=subprocess.CREATE_NEW_CONSOLE)
    else:
        subprocess.Popen(cmd)
