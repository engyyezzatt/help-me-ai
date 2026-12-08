"""To-dos, improvements and follow-ups for each project.

Tasks live in the app's own database (table ``tasks``), never in your project
folders. A task moves through these states:

``suggested`` → (you approve) → ``todo`` → ``doing`` → ``done``

and can be ``dismissed`` at any point. Tasks Claude proposes always start as
``suggested``; nothing it suggests becomes a real to-do until you approve it.

``claude_code_prompt`` turns a task into a ready-to-paste prompt for Claude
Code, which is where changes actually get made.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .db import Database, ProjectRow

STATUSES = ("suggested", "todo", "doing", "done", "dismissed")
OPEN_STATUSES = ("todo", "doing")
KINDS = ("task", "improvement", "bug", "follow-up")
PRIORITIES = ("high", "medium", "low")

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY,
    project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    details     TEXT NOT NULL DEFAULT '',
    kind        TEXT NOT NULL DEFAULT 'task',
    priority    TEXT NOT NULL DEFAULT 'medium',
    status      TEXT NOT NULL DEFAULT 'todo',
    source      TEXT NOT NULL DEFAULT 'user',   -- user | claude
    files       TEXT NOT NULL DEFAULT '[]',     -- JSON list of related file paths
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project_id, status);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Task:
    id: int
    project_id: int | None
    title: str
    details: str
    kind: str
    priority: str
    status: str
    source: str
    files: list[str] = field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""
    project_name: str | None = None


def _check(value: str, allowed: tuple[str, ...], what: str) -> str:
    if value not in allowed:
        raise ValueError(f"Unknown {what}: {value!r} (expected one of {', '.join(allowed)})")
    return value


class TaskStore:
    def __init__(self, db: Database):
        self.db = db
        with db._lock:
            db.conn.executescript(SCHEMA)
            db.conn.commit()

    def add(self, title: str, project_id: int | None = None, details: str = "",
            kind: str = "task", priority: str = "medium", status: str = "todo",
            source: str = "user", files: list[str] | None = None) -> Task:
        title = title.strip()
        if not title:
            raise ValueError("A task needs a title.")
        _check(kind, KINDS, "kind")
        _check(priority, PRIORITIES, "priority")
        _check(status, STATUSES, "status")
        now = _now()
        with self.db._lock:
            cur = self.db.conn.execute(
                "INSERT INTO tasks (project_id, title, details, kind, priority, status, source, "
                "files, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (project_id, title[:200], details.strip(), kind, priority, status, source,
                 json.dumps(files or []), now, now),
            )
            self.db.conn.commit()
        return self.get(cur.lastrowid)  # type: ignore[return-value]

    def update(self, task_id: int, **changes) -> Task:
        allowed = {"title", "details", "kind", "priority", "status", "project_id", "files"}
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"Can't change: {', '.join(sorted(unknown))}")
        if "kind" in changes:
            _check(changes["kind"], KINDS, "kind")
        if "priority" in changes:
            _check(changes["priority"], PRIORITIES, "priority")
        if "status" in changes:
            _check(changes["status"], STATUSES, "status")
        if "files" in changes:
            changes["files"] = json.dumps(changes["files"])
        if not changes:
            return self.get(task_id)  # type: ignore[return-value]
        changes["updated_at"] = _now()
        cols = ", ".join(f"{k} = ?" for k in changes)
        with self.db._lock:
            self.db.conn.execute(f"UPDATE tasks SET {cols} WHERE id = ?", (*changes.values(), task_id))
            self.db.conn.commit()
        task = self.get(task_id)
        if task is None:
            raise ValueError(f"No task {task_id}")
        return task

    def set_status(self, task_id: int, status: str) -> Task:
        return self.update(task_id, status=status)

    def delete(self, task_id: int) -> None:
        with self.db._lock:
            self.db.conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            self.db.conn.commit()

    def get(self, task_id: int) -> Task | None:
        rows = self._query("WHERE t.id = ?", (task_id,))
        return rows[0] if rows else None

    def list(self, project_id: int | None = None,
             statuses: tuple[str, ...] | None = None) -> list[Task]:
        clauses, args = [], []
        if project_id is not None:
            clauses.append("t.project_id = ?")
            args.append(project_id)
        if statuses:
            clauses.append(f"t.status IN ({','.join('?' * len(statuses))})")
            args.extend(statuses)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        return self._query(where, tuple(args))

    def counts(self) -> dict[str, int]:
        with self.db._lock:
            rows = self.db.conn.execute(
                "SELECT status, COUNT(*) AS n FROM tasks GROUP BY status").fetchall()
        return {r["status"]: r["n"] for r in rows}

    def _query(self, where: str, args: tuple) -> list[Task]:
        sql = ("SELECT t.*, p.name AS project_name FROM tasks t "
               "LEFT JOIN projects p ON p.id = t.project_id " + where +
               " ORDER BY CASE t.priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, "
               "t.created_at DESC, t.id DESC")
        with self.db._lock:
            rows = self.db.conn.execute(sql, args).fetchall()
        tasks = []
        for r in rows:
            d = dict(r)
            d["files"] = json.loads(d["files"] or "[]")
            tasks.append(Task(**d))
        return tasks


def claude_code_prompt(task: Task, project: ProjectRow | None) -> str:
    """Build a prompt to paste into Claude Code to carry out ``task``."""
    lines = []
    if project:
        lines.append(f"Project: {project.name} ({project.path})")
        if project.git_branch:
            lines.append(f"Current branch: {project.git_branch}")
        lines.append("")
    label = {"bug": "Fix this bug", "improvement": "Make this improvement",
             "follow-up": "Follow up on this"}.get(task.kind, "Do this task")
    lines.append(f"{label}: {task.title}")
    if task.details:
        lines += ["", task.details]
    if task.files:
        lines += ["", "Relevant files:"] + [f"- {f}" for f in task.files]
    lines += [
        "",
        "Before changing anything, read the relevant code and briefly explain your plan. "
        "Keep the change focused on this task, follow the project's existing style and "
        "conventions (check CLAUDE.md or README if present), and add or update tests where "
        "it makes sense. When you're done, summarise what changed and how you verified it.",
    ]
    return "\n".join(lines)
