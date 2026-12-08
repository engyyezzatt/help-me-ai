"""Plain-language text for the UI: greetings, times, project health, activity.

Kept out of ``ui/`` so it can be tested without a window.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

EVENT_VERBS = {"created": "Added", "modified": "Edited", "deleted": "Deleted", "moved": "Moved"}

# Soft colours for project avatars (background, text), picked by name.
AVATAR_COLOURS = (
    ("#e0e7ff", "#3730a3"), ("#dcfce7", "#166534"), ("#fef3c7", "#92400e"),
    ("#fce7f3", "#9d174d"), ("#e0f2fe", "#075985"), ("#ede9fe", "#5b21b6"),
    ("#ffedd5", "#9a3412"), ("#ccfbf1", "#115e59"),
)


def _parse(iso: str | None) -> datetime | None:
    if not iso:
        return None
    try:
        then = datetime.fromisoformat(iso)
    except ValueError:
        return None
    return then if then.tzinfo else then.replace(tzinfo=timezone.utc)


def greeting(now: datetime | None = None) -> str:
    hour = (now or datetime.now()).hour
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 18:
        return "Good afternoon"
    return "Good evening"


def time_ago(iso: str | None, now: datetime | None = None) -> str:
    """Turn an ISO timestamp into friendly text like '3 hours ago'."""
    then = _parse(iso)
    if then is None:
        return iso or "unknown"
    seconds = int(((now or datetime.now(timezone.utc)) - then).total_seconds())
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= size:
            n = seconds // size
            return f"{n} {unit}{'s' if n != 1 else ''} ago"
    return "just now"


def day_group(iso: str | None, now: datetime | None = None) -> str:
    """'Today', 'Yesterday' or 'Earlier', in local time."""
    then = _parse(iso)
    if then is None:
        return "Earlier"
    local_now = (now or datetime.now(timezone.utc)).astimezone()
    days = (local_now.date() - then.astimezone().date()).days
    return "Today" if days <= 0 else "Yesterday" if days == 1 else "Earlier"


def plural(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def avatar(name: str) -> tuple[str, str, str]:
    """(letter, background, text colour) for a project's avatar."""
    letter = (name.strip()[:1] or "?").upper()
    bg, fg = AVATAR_COLOURS[sum(map(ord, name)) % len(AVATAR_COLOURS)]
    return letter, bg, fg


@dataclass
class Health:
    text: str
    icon: str
    tone: str  # good, warn, neutral


def project_health(is_git: bool, changed: int | None) -> Health:
    """One friendly line about a project's Git state."""
    if not is_git:
        return Health("Not using Git", "folder_off", "neutral")
    if not changed:
        return Health("Everything is committed", "check_circle", "good")
    return Health(f"{plural(changed, 'file')} not committed yet", "pending", "warn")


def split_path(rel_path: str) -> tuple[str, str]:
    """'src/app/main.py' -> ('main.py', 'src/app')."""
    rel = rel_path.replace("\\", "/")
    folder, _, name = rel.rpartition("/")
    return name or rel, folder


def summary_sentence(projects: int, changes_today: int, uncommitted: int, suggested: int) -> str:
    """The one-line overview at the top of the Home page."""
    if not projects:
        return "Add a project folder to get started."
    parts = [f"You're keeping an eye on {plural(projects, 'project')}"]
    parts.append(f"{plural(changes_today, 'file')} changed today" if changes_today
                 else "nothing has changed today")
    text = ", ".join(parts) + "."
    extras = []
    if uncommitted:
        extras.append(f"{plural(uncommitted, 'file')} waiting to be committed")
    if suggested:
        extras.append(f"{plural(suggested, 'suggestion')} from Claude to review")
    if extras:
        text += " Waiting for you: " + " and ".join(extras) + "."
    return text
