"""Local SQLite storage for watched folders and discovered projects.

The database lives in the app data folder (see ``config.py``), never inside
a watched folder. Tables:

* ``watched_folders``: folders the user chose to monitor.
* ``projects``: projects found inside those folders, with a snapshot of
  their Git state and file activity from the last scan.
* ``file_events``: the live activity log (created / modified / deleted /
  moved files), filled by the file watcher.

The file watcher writes from its own thread, so every method takes
``self._lock`` around its SQL. One connection is shared by all threads.
"""

from __future__ import annotations

import json
import sqlite3
import threading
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

CREATE TABLE IF NOT EXISTS file_events (
    id          INTEGER PRIMARY KEY,
    project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    path        TEXT NOT NULL,          -- absolute path
    rel_path    TEXT NOT NULL,          -- path relative to the project
    event       TEXT NOT NULL,          -- created | modified | deleted | moved
    at          TEXT NOT NULL           -- ISO 8601, UTC
);
CREATE INDEX IF NOT EXISTS idx_file_events_at ON file_events(at);
CREATE INDEX IF NOT EXISTS idx_file_events_project ON file_events(project_id, at);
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


@dataclass
class FileEvent:
    id: int
    project_id: int | None
    path: str
    rel_path: str
    event: str
    at: str
    project_name: str | None = None


class Database:
    """A thin, thread-safe wrapper around the app's SQLite database."""

    def __init__(self, path: Path | str):
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self.conn.execute("PRAGMA foreign_keys = ON")
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    # ---- watched folders -------------------------------------------------

    def add_folder(self, path: Path | str) -> WatchedFolder:
        """Start watching ``path``. Adding the same folder twice is a no-op."""
        resolved = str(Path(path).resolve())
        with self._lock:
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
        with self._lock:
            self.conn.execute("DELETE FROM watched_folders WHERE id = ?", (folder_id,))
            self.conn.commit()

    def list_folders(self) -> list[WatchedFolder]:
        with self._lock:
            rows = self.conn.execute("SELECT * FROM watched_folders ORDER BY path").fetchall()
        return [WatchedFolder(**dict(r)) for r in rows]

    # ---- projects ---------------------------------------------------------

    def replace_projects(self, folder_id: int, projects: list[ProjectInfo]) -> None:
        """Store the result of scanning one folder.

        Projects keep their id across rescans (matched by path), so their
        activity history survives. Projects that disappeared are removed.
        """
        now = _now()
        with self._lock, self.conn:
            keep = [str(p.path) for p in projects]
            placeholders = ",".join("?" * len(keep)) or "''"
            self.conn.execute(
                f"DELETE FROM projects WHERE folder_id = ? AND path NOT IN ({placeholders})",
                (folder_id, *keep),
            )
            for p in projects:
                g = p.git
                self.conn.execute(
                    """INSERT INTO projects (
                        folder_id, path, name, kinds, is_git, git_branch,
                        git_last_commit_msg, git_last_commit_at, git_changed_files,
                        file_count, last_modified, scanned_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(path) DO UPDATE SET
                        folder_id = excluded.folder_id, name = excluded.name,
                        kinds = excluded.kinds, is_git = excluded.is_git,
                        git_branch = excluded.git_branch,
                        git_last_commit_msg = excluded.git_last_commit_msg,
                        git_last_commit_at = excluded.git_last_commit_at,
                        git_changed_files = excluded.git_changed_files,
                        file_count = excluded.file_count,
                        last_modified = excluded.last_modified,
                        scanned_at = excluded.scanned_at""",
                    (
                        folder_id, str(p.path), p.name, json.dumps(p.kinds), int(p.is_git),
                        g.branch if g else None,
                        g.last_commit_message if g else None,
                        g.last_commit_at if g else None,
                        g.changed_files if g else None,
                        p.file_count, p.last_modified, now,
                    ),
                )

    @staticmethod
    def _to_project(row: sqlite3.Row) -> ProjectRow:
        d = dict(row)
        d["kinds"] = json.loads(d["kinds"])
        d["is_git"] = bool(d["is_git"])
        return ProjectRow(**d)

    def list_projects(self) -> list[ProjectRow]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM projects ORDER BY last_modified DESC, name"
            ).fetchall()
        return [self._to_project(r) for r in rows]

    def get_project(self, project_id: int) -> ProjectRow | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
        return self._to_project(row) if row else None

    def update_project_git(self, project_id: int, git) -> None:
        """Save fresh Git info (a ``GitInfo`` or None) for one project."""
        with self._lock:
            self.conn.execute(
                """UPDATE projects SET git_branch = ?, git_last_commit_msg = ?,
                   git_last_commit_at = ?, git_changed_files = ? WHERE id = ?""",
                (
                    git.branch if git else None,
                    git.last_commit_message if git else None,
                    git.last_commit_at if git else None,
                    git.changed_files if git else None,
                    project_id,
                ),
            )
            self.conn.commit()

    def update_project_files(self, project_id: int, file_count: int,
                             last_modified: str | None) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE projects SET file_count = ?, last_modified = ? WHERE id = ?",
                (file_count, last_modified, project_id),
            )
            self.conn.commit()

    # ---- activity log -----------------------------------------------------

    def add_event(self, project_id: int | None, path: str, rel_path: str,
                  event: str, at: str | None = None) -> None:
        at = at or _now()
        with self._lock:
            self.conn.execute(
                "INSERT INTO file_events (project_id, path, rel_path, event, at) "
                "VALUES (?, ?, ?, ?, ?)",
                (project_id, path, rel_path, event, at),
            )
            if project_id is not None:
                self.conn.execute(
                    "UPDATE projects SET last_modified = ? WHERE id = ? "
                    "AND (last_modified IS NULL OR last_modified < ?)",
                    (at, project_id, at),
                )
            self.conn.commit()

    def recent_events(self, limit: int = 50, project_id: int | None = None) -> list[FileEvent]:
        sql = ("SELECT e.*, p.name AS project_name FROM file_events e "
               "LEFT JOIN projects p ON p.id = e.project_id")
        args: tuple = ()
        if project_id is not None:
            sql += " WHERE e.project_id = ?"
            args = (project_id,)
        sql += " ORDER BY e.at DESC, e.id DESC LIMIT ?"
        with self._lock:
            rows = self.conn.execute(sql, (*args, limit)).fetchall()
        return [FileEvent(**dict(r)) for r in rows]

    def count_events_since(self, since_iso: str) -> int:
        with self._lock:
            return self.conn.execute(
                "SELECT COUNT(*) FROM file_events WHERE at >= ?", (since_iso,)
            ).fetchone()[0]

    def prune_events(self, older_than_iso: str) -> int:
        """Delete activity older than the given time. Returns rows deleted."""
        with self._lock:
            cur = self.conn.execute("DELETE FROM file_events WHERE at < ?", (older_than_iso,))
            self.conn.commit()
            return cur.rowcount
