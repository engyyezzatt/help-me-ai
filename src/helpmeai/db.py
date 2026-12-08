"""Local SQLite storage for watched folders and discovered projects.

The database lives in the app data folder (see ``config.py``), never inside
a watched folder. Tables:

* ``watched_folders``: folders the user chose to monitor.
* ``projects``: projects found inside those folders, with a snapshot of
  their Git state and file activity from the last scan.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .scanner import ProjectInfo

SCHEMA = """
CREATE TABLE IF NOT EXISTS watched_folders (
    id         INTEGER PRIMARY KEY,
    path       TEXT NOT NULL UNIQUE,
    added_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id                   INTEGER PRIMARY KEY,
    folder_id            INTEGER NOT NULL REFERENCES watched_folders(id) ON DELETE CASCADE,
    path                 TEXT NOT NULL UNIQUE,
    name                 TEXT NOT NULL,
    kinds                TEXT NOT NULL,          -- JSON list, e.g. ["Python"]
    is_git               INTEGER NOT NULL,
    git_branch           TEXT,
    git_last_commit_msg  TEXT,
    git_last_commit_at   TEXT,
    git_changed_files    INTEGER,
    file_count           INTEGER NOT NULL,
    last_modified        TEXT,
    scanned_at           TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class WatchedFolder:
    id: int
    path: str
    added_at: str


@dataclass
class ProjectRow:
    id: int
    folder_id: int
    path: str
    name: str
    kinds: list[str]
    is_git: bool
    git_branch: str | None
    git_last_commit_msg: str | None
    git_last_commit_at: str | None
    git_changed_files: int | None
    file_count: int
    last_modified: str | None
    scanned_at: str


class Database:
    """A thin wrapper around the app's SQLite database."""

    def __init__(self, path: Path | str):
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ---- watched folders -------------------------------------------------

    def add_folder(self, path: Path | str) -> WatchedFolder:
        """Start watching ``path``. Adding the same folder twice is a no-op."""
        resolved = str(Path(path).resolve())
        self.conn.execute(
            "INSERT OR IGNORE INTO watched_folders (path, added_at) VALUES (?, ?)",
            (resolved, _now()),
        )
        self.conn.commit()
        row = self.conn.execute(
            "SELECT * FROM watched_folders WHERE path = ?", (resolved,)
        ).fetchone()
        return WatchedFolder(**dict(row))

    def remove_folder(self, folder_id: int) -> None:
        """Stop watching a folder and forget its projects (files are untouched)."""
        self.conn.execute("DELETE FROM watched_folders WHERE id = ?", (folder_id,))
        self.conn.commit()

    def list_folders(self) -> list[WatchedFolder]:
        rows = self.conn.execute("SELECT * FROM watched_folders ORDER BY path").fetchall()
        return [WatchedFolder(**dict(r)) for r in rows]

    # ---- projects ---------------------------------------------------------

    def replace_projects(self, folder_id: int, projects: list[ProjectInfo]) -> None:
        """Store the result of scanning one folder, replacing the previous scan."""
        now = _now()
        with self.conn:
            self.conn.execute("DELETE FROM projects WHERE folder_id = ?", (folder_id,))
            for p in projects:
                g = p.git
                self.conn.execute(
                    """INSERT OR REPLACE INTO projects (
                        folder_id, path, name, kinds, is_git, git_branch,
                        git_last_commit_msg, git_last_commit_at, git_changed_files,
                        file_count, last_modified, scanned_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        folder_id, str(p.path), p.name, json.dumps(p.kinds), int(p.is_git),
                        g.branch if g else None,
                        g.last_commit_message if g else None,
                        g.last_commit_at if g else None,
                        g.changed_files if g else None,
                        p.file_count, p.last_modified, now,
                    ),
                )

    def list_projects(self) -> list[ProjectRow]:
        rows = self.conn.execute(
            "SELECT * FROM projects ORDER BY last_modified DESC, name"
        ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d["kinds"] = json.loads(d["kinds"])
            d["is_git"] = bool(d["is_git"])
            result.append(ProjectRow(**d))
        return result
