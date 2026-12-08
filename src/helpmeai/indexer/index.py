"""The search index: SQLite full-text search (FTS5) over project files.

Tables (created in the same database as everything else):

* ``indexed_files``: one row per file we looked at, with its size and
  modification time (so unchanged files are skipped next time), how many
  chunks it produced (``chunk_count``), and an error message if reading failed.
* ``chunks``: an FTS5 virtual table holding the text of every chunk.

Indexing is incremental: ``index_project`` compares each file's size and
modification time with what is stored and only re-reads files that changed.
Files that disappeared are removed from the index.

Search uses SQLite's built-in BM25 ranking. The user's words are each
quoted and combined with OR, so any word can match but chunks matching more
words rank higher. Nothing here writes outside the app's own database.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..db import Database, ProjectRow
from ..scanner import is_ignored_dir
from .chunker import chunk_text
from .parsers import extract_text, is_supported

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS indexed_files (
    id          INTEGER PRIMARY KEY,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    path        TEXT NOT NULL UNIQUE,
    rel_path    TEXT NOT NULL,
    size        INTEGER NOT NULL,
    mtime       REAL NOT NULL,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    error       TEXT
);
CREATE INDEX IF NOT EXISTS idx_indexed_files_project ON indexed_files(project_id);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(
    text,
    rel_path,
    file_id UNINDEXED,
    project_id UNINDEXED,
    start_line UNINDEXED,
    end_line UNINDEXED,
    tokenize = 'porter unicode61'
);
"""

MAX_FILES_PER_PROJECT = 20_000


@dataclass
class SearchHit:
    project_id: int
    project_name: str
    path: str
    rel_path: str
    start_line: int
    end_line: int
    snippet: str
    text: str


@dataclass
class IndexStats:
    files: int
    chunks: int
    errors: int


def build_match_query(query: str) -> str | None:
    """Turn free text into a safe FTS5 query, or None if it has no words."""
    words = re.findall(r"\w+", query.lower())
    if not words:
        return None
    unique = list(dict.fromkeys(words))[:20]
    return " OR ".join(f'"{w}"' for w in unique)


def iter_project_files(root: Path):
    """Yield every supported file in a project, skipping ignored folders."""
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not is_ignored_dir(d) and not d.startswith(".")]
        for name in filenames:
            path = Path(dirpath) / name
            if is_supported(path):
                yield path
                count += 1
                if count >= MAX_FILES_PER_PROJECT:
                    return


class SearchIndex:
    def __init__(self, db: Database):
        self.db = db
        with db._lock:
            db.conn.executescript(SCHEMA)
            db.conn.commit()

    # ---- writing -------------------------------------------------------------

    def _delete_file_rows(self, file_id: int) -> None:
        self.db.conn.execute("DELETE FROM chunks WHERE file_id = ?", (file_id,))
        self.db.conn.execute("DELETE FROM indexed_files WHERE id = ?", (file_id,))

    def index_file(self, project: ProjectRow, path: Path) -> bool:
        """(Re)index one file. Returns True if it was read, False if unchanged."""
        try:
            st = path.stat()
        except OSError:
            self.remove_file(path)
            return False
        with self.db._lock:
            row = self.db.conn.execute(
                "SELECT id, size, mtime FROM indexed_files WHERE path = ?", (str(path),)
            ).fetchone()
        if row and row["size"] == st.st_size and row["mtime"] == st.st_mtime:
            return False

        error = None
        try:
            text = extract_text(path)
        except Exception as exc:  # a broken PDF must not stop indexing
            text, error = None, f"{type(exc).__name__}: {exc}"[:300]
        pieces = chunk_text(text) if text else []
        rel = str(path.relative_to(project.path)) if path.is_relative_to(project.path) else path.name

        with self.db._lock, self.db.conn:
            if row:
                self._delete_file_rows(row["id"])
            cur = self.db.conn.execute(
                "INSERT INTO indexed_files (project_id, path, rel_path, size, mtime, chunk_count, error) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (project.id, str(path), rel, st.st_size, st.st_mtime, len(pieces), error),
            )
            file_id = cur.lastrowid
            self.db.conn.executemany(
                "INSERT INTO chunks (text, rel_path, file_id, project_id, start_line, end_line) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [(c.text, rel, file_id, project.id, c.start_line, c.end_line) for c in pieces],
            )
        return True

    def remove_file(self, path: Path) -> None:
        with self.db._lock, self.db.conn:
            row = self.db.conn.execute(
                "SELECT id FROM indexed_files WHERE path = ?", (str(path),)
            ).fetchone()
            if row:
                self._delete_file_rows(row["id"])

    def index_project(self, project: ProjectRow,
                      progress: Callable[[int, int], None] | None = None) -> int:
        """Bring one project's index up to date. Returns files (re)read."""
        root = Path(project.path)
        files = list(iter_project_files(root)) if root.is_dir() else []
        changed = 0
        for i, path in enumerate(files, start=1):
            if self.index_file(project, path):
                changed += 1
            if progress and (i % 25 == 0 or i == len(files)):
                progress(i, len(files))
        # forget files that are gone
        present = {str(p) for p in files}
        with self.db._lock:
            known = self.db.conn.execute(
                "SELECT id, path FROM indexed_files WHERE project_id = ?", (project.id,)
            ).fetchall()
        gone = [r["id"] for r in known if r["path"] not in present]
        if gone:
            with self.db._lock, self.db.conn:
                for file_id in gone:
                    self._delete_file_rows(file_id)
        return changed

    def remove_orphans(self) -> None:
        """Drop chunks whose project no longer exists (FTS has no foreign keys)."""
        with self.db._lock, self.db.conn:
            self.db.conn.execute(
                "DELETE FROM chunks WHERE file_id NOT IN (SELECT id FROM indexed_files)")

    # ---- reading -------------------------------------------------------------

    def search(self, query: str, project_id: int | None = None, limit: int = 8) -> list[SearchHit]:
        match = build_match_query(query)
        if match is None:
            return []
        sql = (
            "SELECT chunks.project_id, p.name AS project_name, f.path, chunks.rel_path, "
            "chunks.start_line, chunks.end_line, chunks.text, "
            "snippet(chunks, 0, '[', ']', ' … ', 24) AS snippet "
            "FROM chunks JOIN indexed_files f ON f.id = chunks.file_id "
            "JOIN projects p ON p.id = chunks.project_id "
            "WHERE chunks MATCH ?"
        )
        args: list = [match]
        if project_id is not None:
            sql += " AND chunks.project_id = ?"
            args.append(project_id)
        sql += " ORDER BY bm25(chunks, 1.0, 2.0) LIMIT ?"
        args.append(limit)
        with self.db._lock:
            rows = self.db.conn.execute(sql, args).fetchall()
        return [SearchHit(
            project_id=r["project_id"], project_name=r["project_name"], path=r["path"],
            rel_path=r["rel_path"], start_line=int(r["start_line"]), end_line=int(r["end_line"]),
            snippet=r["snippet"], text=r["text"],
        ) for r in rows]

    def stats(self, project_id: int | None = None) -> IndexStats:
        where, args = ("WHERE project_id = ?", (project_id,)) if project_id is not None else ("", ())
        with self.db._lock:
            row = self.db.conn.execute(
                f"SELECT COUNT(*) AS files, COALESCE(SUM(chunk_count), 0) AS chunks, "
                f"COUNT(error) AS errors FROM indexed_files {where}", args
            ).fetchone()
        return IndexStats(row["files"], row["chunks"], row["errors"])
