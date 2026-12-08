"""Read-only Git information for a project folder.

Safety rule: this module may only run the Git subcommands listed in
``READ_ONLY_COMMANDS``. Anything else raises ``PermissionError`` before a
process is started. These commands only read the repository; they never
change files, branches, or history.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

# The only Git subcommands this app is allowed to run.
READ_ONLY_COMMANDS = frozenset({"rev-parse", "log", "status"})

_TIMEOUT_SECONDS = 10


@dataclass
class GitInfo:
    """A snapshot of a repository's state."""

    branch: str | None
    last_commit_message: str | None
    last_commit_at: str | None  # ISO 8601 timestamp
    changed_files: int  # files with uncommitted changes (including untracked)


def git_available() -> bool:
    """Return True if a ``git`` executable is on PATH."""
    return shutil.which("git") is not None


def _run_git(repo: Path, *args: str) -> str | None:
    """Run a read-only git command in ``repo`` and return its stdout.

    Returns None if git is missing, the command fails, or it times out.
    """
    if not args or args[0] not in READ_ONLY_COMMANDS:
        raise PermissionError(f"Git command not allowed: {args[:1]}")
    if not git_available():
        return None
    kwargs: dict = {}
    if os.name == "nt":
        # Stop a console window flashing up on Windows.
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_TIMEOUT_SECONDS,
            check=False,
            **kwargs,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout


def is_git_repo(path: Path) -> bool:
    """Return True if ``path`` is the top folder of a Git repository."""
    return (path / ".git").exists()


def read_git_info(repo: Path) -> GitInfo | None:
    """Collect branch, last commit, and uncommitted change count for ``repo``."""
    if not is_git_repo(repo) or not git_available():
        return None

    branch = _run_git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    log = _run_git(repo, "log", "-1", "--format=%cI%x00%s")
    status = _run_git(repo, "status", "--porcelain")

    last_at = last_msg = None
    if log and "\x00" in log:
        last_at, last_msg = log.strip().split("\x00", 1)

    changed = len([line for line in (status or "").splitlines() if line.strip()])
    return GitInfo(
        branch=branch.strip() if branch else None,
        last_commit_message=last_msg,
        last_commit_at=last_at,
        changed_files=changed,
    )


@dataclass
class ChangedFile:
    """One line of ``git status``: a short status code and a path."""

    status: str  # e.g. "M", "A", "D", "??" (untracked), "R" (renamed)
    path: str


_STATUS_LABELS = {
    "M": "modified", "A": "added", "D": "deleted", "R": "renamed",
    "C": "copied", "U": "conflict", "??": "untracked",
}


def status_label(code: str) -> str:
    """Turn a git status code like ``"M"`` into a word like ``"modified"``."""
    return _STATUS_LABELS.get(code, code)


def changed_files(repo: Path, limit: int = 200) -> list[ChangedFile]:
    """List files with uncommitted changes in ``repo`` (at most ``limit``)."""
    if not is_git_repo(repo):
        return []
    out = _run_git(repo, "status", "--porcelain")
    files: list[ChangedFile] = []
    for line in (out or "").splitlines():
        if len(line) < 4:
            continue
        code = line[:2].strip() or line[:2]
        code = "??" if code == "??" else code[0]
        path = line[3:]
        if " -> " in path:  # renames show "old -> new"
            path = path.split(" -> ", 1)[1]
        files.append(ChangedFile(status=code, path=path.strip('"')))
        if len(files) >= limit:
            break
    return files
