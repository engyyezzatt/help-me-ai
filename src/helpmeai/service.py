"""App logic that sits between the UI and storage.

Keeping this separate from the UI means it can be tested without opening a
window, and later steps (indexing, Claude) can reuse it.

Live updates work like this:

1. ``FolderWatcher`` notices a change and ``ChangeRecorder`` writes it to the
   activity log, then calls ``_bump`` which increases ``version``.
2. The UI polls ``version`` every couple of seconds and redraws when it
   changes. It also calls ``refresh_dirty_projects`` so Git status and file
   counts of changed projects stay current.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .db import Database, FileEvent, ProjectRow, WatchedFolder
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


class WorkspaceService:
    def __init__(self, db: Database, watch: bool = False):
        self.db = db
        self.version = 0
        self._version_lock = threading.Lock()
        self.recorder = ChangeRecorder(db, on_change=self._bump)
        self.watcher = FolderWatcher(self.recorder)
        cutoff = datetime.now(timezone.utc) - timedelta(days=EVENT_RETENTION_DAYS)
        db.prune_events(cutoff.isoformat(timespec="seconds"))
        if watch:
            self.start_watching()

    def _bump(self) -> None:
        with self._version_lock:
            self.version += 1

    # ---- watching -----------------------------------------------------------

    def start_watching(self) -> None:
        self.watcher.sync([f.path for f in self.db.list_folders()])

    def stop_watching(self) -> None:
        self.watcher.stop()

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

    def stats(self) -> DashboardStats:
        projects = self.db.list_projects()
        midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        return DashboardStats(
            projects=len(projects),
            git_repos=sum(p.is_git for p in projects),
            changes_today=self.db.count_events_since(
                midnight.astimezone(timezone.utc).isoformat(timespec="seconds")),
            uncommitted_files=sum(p.git_changed_files or 0 for p in projects),
            watching=self.watcher.running,
        )
