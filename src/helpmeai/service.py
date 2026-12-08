"""App logic that sits between the UI and storage.

Keeping this separate from the UI means it can be tested without opening a
window, and later steps (indexing, Claude) can reuse it.

Live updates work like this:

1. ``FolderWatcher`` notices a change and ``ChangeRecorder`` writes it to the
   activity log, then calls ``_bump`` which increases ``version``.
2. The UI polls ``version`` every couple of seconds and redraws when it
   changes. It also calls ``refresh_dirty_projects`` so Git status and file
   counts of changed projects stay current, and queues them for re-indexing.

Indexing runs on its own background thread (``IndexWorker``). Every project
is checked when the app starts, when its folder is added, and whenever its
files change. Only changed files are re-read.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .assistant.chat import Assistant, Reply, suggestion_request
from .assistant.tools import WorkspaceTools
from .assistant.usage import UsageTracker
from .config import load_settings
from .db import Database, FileEvent, ProjectRow, WatchedFolder
from .indexer.index import IndexStats, SearchIndex
from .indexer.worker import IndexStatus, IndexWorker
from .tasks import OPEN_STATUSES, Task, TaskStore, claude_code_prompt
from .git_info import ChangedFile, changed_files, read_git_info
from .scanner import scan_folder, summarize_files
from .watcher import ChangeRecorder, FolderWatcher

EVENT_RETENTION_DAYS = 30


@dataclass
class DashboardStats:
    projects: int
    git_repos: int
    changes_today: int
    uncommitted_files: int
    watching: bool
    indexed_files: int
    index_errors: int
    indexing: IndexStatus
    open_tasks: int
    suggested_tasks: int


class WorkspaceService:
    def __init__(self, db: Database, watch: bool = False):
        self.db = db
        self.version = 0
        self._version_lock = threading.Lock()
        self.recorder = ChangeRecorder(db, on_change=self._bump)
        self.watcher = FolderWatcher(self.recorder)
        self.index = SearchIndex(db)
        self.index.remove_orphans()
        self.indexer = IndexWorker(db, self.index, on_change=self._bump)
        self.tasks = TaskStore(db)
        self.usage = UsageTracker()  # tokens used and plan limit, this session
        self.tools = WorkspaceTools(db, self.index, self.tasks)
        cutoff = datetime.now(timezone.utc) - timedelta(days=EVENT_RETENTION_DAYS)
        db.prune_events(cutoff.isoformat(timespec="seconds"))
        if watch:
            self.start_watching()

    def _bump(self) -> None:
        with self._version_lock:
            self.version += 1

    # ---- watching -----------------------------------------------------------

    def start_watching(self) -> None:
        """Start the file watcher and the indexer, and check every project."""
        self.watcher.sync([f.path for f in self.db.list_folders()])
        self.indexer.start()
        for p in self.db.list_projects():
            self.indexer.enqueue(p.id)

    def stop_watching(self) -> None:
        self.watcher.stop()
        self.indexer.stop()

    def _sync_watcher(self) -> None:
        if self.watcher.running:
            self.watcher.sync([f.path for f in self.db.list_folders()])
        else:
            self.recorder.reload_projects()

    # ---- folders --------------------------------------------------------

    def add_folder(self, path: str | Path) -> WatchedFolder:
        """Watch a new folder and scan it right away."""
        folder_path = Path(path).expanduser()
        if not folder_path.is_dir():
            raise ValueError(f"Not a folder: {folder_path}")
        folder = self.db.add_folder(folder_path)
        self.rescan_folder(folder)
        self._sync_watcher()
        if self.indexer._thread is not None:
            for p in self.db.list_projects():
                if p.folder_id == folder.id:
                    self.indexer.enqueue(p.id)
        self._bump()
        return folder

    def remove_folder(self, folder_id: int) -> None:
        self.db.remove_folder(folder_id)
        self._sync_watcher()
        self._bump()

    def rescan_folder(self, folder: WatchedFolder) -> None:
        path = Path(folder.path)
        projects = scan_folder(path) if path.is_dir() else []
        self.db.replace_projects(folder.id, projects)
        self.recorder.reload_projects()

    def rescan_all(self) -> None:
        for folder in self.db.list_folders():
            self.rescan_folder(folder)
        self._bump()

    def refresh_dirty_projects(self) -> int:
        """Re-read Git state and file counts for projects that changed."""
        dirty = self.recorder.take_dirty_projects()
        for pid in dirty:
            project = self.db.get_project(pid)
            if project is None:
                continue
            path = Path(project.path)
            if project.is_git:
                self.db.update_project_git(pid, read_git_info(path))
            count, last = summarize_files(path)
            self.db.update_project_files(pid, count, max(filter(None, [last, project.last_modified]), default=None))
            if self.indexer._thread is not None:
                self.indexer.enqueue(pid)
        if dirty:
            self._bump()
        return len(dirty)

    # ---- reads ---------------------------------------------------------------

    def folders(self) -> list[WatchedFolder]:
        return self.db.list_folders()

    def projects(self) -> list[ProjectRow]:
        return self.db.list_projects()

    def project(self, project_id: int) -> ProjectRow | None:
        return self.db.get_project(project_id)

    def recent_activity(self, limit: int = 50, project_id: int | None = None) -> list[FileEvent]:
        return self.db.recent_events(limit, project_id)

    def git_changes(self, project_id: int) -> list[ChangedFile]:
        project = self.db.get_project(project_id)
        if not project or not project.is_git:
            return []
        return changed_files(Path(project.path))

    def index_stats(self, project_id: int | None = None) -> IndexStats:
        return self.index.stats(project_id)

    def new_assistant(self):
        """Start a fresh conversation with the current settings.

        Uses the Claude subscription (Claude Code sign-in) by default, or the
        Claude API when Settings say so. Both have the same ``ask`` method.
        """
        settings = load_settings()
        if settings.provider == "api_key":
            return Assistant(self.tools, settings)
        from .assistant.subscription import SubscriptionAssistant
        return SubscriptionAssistant(self.tools, settings)

    def record_usage(self, reply) -> None:
        """Add a reply's token usage and plan limit to the session totals."""
        self.usage.record(getattr(reply, "usage", None), getattr(reply, "plan", None))

    # ---- tasks ----------------------------------------------------------------

    def task_list(self, project_id: int | None = None,
                  statuses: tuple[str, ...] | None = None) -> list[Task]:
        return self.tasks.list(project_id, statuses)

    def add_task(self, title: str, **fields) -> Task:
        task = self.tasks.add(title, **fields)
        self._bump()
        return task

    def update_task(self, task_id: int, **changes) -> Task:
        task = self.tasks.update(task_id, **changes)
        self._bump()
        return task

    def delete_task(self, task_id: int) -> None:
        self.tasks.delete(task_id)
        self._bump()

    def task_prompt(self, task_id: int) -> str:
        task = self.tasks.get(task_id)
        if task is None:
            raise ValueError(f"No task {task_id}")
        project = self.db.get_project(task.project_id) if task.project_id else None
        return claude_code_prompt(task, project)

    def suggest_tasks(self, project_id: int, on_step=None,
                      assistant=None) -> tuple[Reply, list[Task]]:
        """Ask Claude to review a project and save its ideas as suggestions."""
        project = self.db.get_project(project_id)
        if project is None:
            raise ValueError("Unknown project")
        before = {t.id for t in self.tasks.list(project_id)}
        recent = [f"{e.event} {e.rel_path} ({e.at})"
                  for e in self.db.recent_events(25, project_id)]
        changes = [f"{c.status} {c.path}" for c in self.git_changes(project_id)][:40]
        current = [f"[{t.status}] {t.title}" for t in self.tasks.list(project_id)
                   if t.status != "dismissed"]
        chat = assistant or self.new_assistant()
        reply = chat.ask(suggestion_request(project, recent, changes, current), on_step)
        self.record_usage(reply)
        new = [t for t in self.tasks.list(project_id) if t.id not in before]
        self._bump()
        return reply, new

    def stats(self) -> DashboardStats:
        projects = self.db.list_projects()
        index_stats = self.index.stats()
        task_counts = self.tasks.counts()
        midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        return DashboardStats(
            projects=len(projects),
            git_repos=sum(p.is_git for p in projects),
            changes_today=self.db.count_events_since(
                midnight.astimezone(timezone.utc).isoformat(timespec="seconds")),
            uncommitted_files=sum(p.git_changed_files or 0 for p in projects),
            watching=self.watcher.running,
            indexed_files=index_stats.files,
            index_errors=index_stats.errors,
            indexing=self.indexer.status,
            open_tasks=sum(n for s, n in task_counts.items() if s in OPEN_STATUSES),
            suggested_tasks=task_counts.get("suggested", 0),
        )
