"""Watch the chosen folders for file changes and record them.

There are two parts:

* ``ChangeRecorder`` holds the logic. It decides whether a change is worth
  recording (skipping things like ``node_modules`` and editor temp files),
  works out which project the file belongs to, drops duplicate events that
  arrive in quick bursts (including the "modified" that follows a
  "created" on Windows), writes the change to the activity log, and marks
  the project as needing a Git refresh. It has no threads, so it is easy to
  test.
* ``FolderWatcher`` connects ``ChangeRecorder`` to the ``watchdog``
  library, which receives change notifications from Windows (or macOS and
  Linux) on a background thread.

Watching is passive: the operating system tells us about changes. Nothing
here opens, writes or runs anything inside the watched folders.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path, PurePath
from typing import Callable

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from .db import Database
from .scanner import is_ignored_dir

log = logging.getLogger(__name__)

# Temporary files editors and Office create while saving.
IGNORED_SUFFIXES = (".tmp", ".swp", ".swx", ".swo", ".part", ".crdownload", ".lock", "~")
IGNORED_PREFIXES = ("~$", ".#", ".~lock")
IGNORED_NAMES = frozenset({".DS_Store", "Thumbs.db", "desktop.ini", "4913"})

DEBOUNCE_SECONDS = 2.0  # one event per file and kind within this window


def is_ignored(path: str | PurePath) -> bool:
    """Return True for changes we don't want in the activity log."""
    p = PurePath(path)
    if any(is_ignored_dir(part) for part in p.parts[:-1]):
        return True
    name = p.name
    return (
        name in IGNORED_NAMES
        or name.startswith(IGNORED_PREFIXES)
        or name.endswith(IGNORED_SUFFIXES)
    )


class ChangeRecorder:
    """Turn raw file events into activity log entries."""

    def __init__(self, db: Database, on_change: Callable[[], None] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.db = db
        self.on_change = on_change
        self._clock = clock
        self._projects: list[tuple[str, int]] = []  # (path, id), longest path first
        self._recent: dict[tuple[str, str], float] = {}
        self._dirty: set[int] = set()
        self._lock = threading.Lock()
        self.reload_projects()

    def reload_projects(self) -> None:
        """Refresh the path-to-project lookup after a scan."""
        projects = [(str(Path(p.path)), p.id) for p in self.db.list_projects()]
        projects.sort(key=lambda item: len(item[0]), reverse=True)
        with self._lock:
            self._projects = projects

    def project_for(self, path: str) -> tuple[int, str] | None:
        """Return ``(project_id, relative_path)`` for a file, or None."""
        p = Path(path)
        with self._lock:
            projects = list(self._projects)
        for root, pid in projects:
            try:
                rel = p.relative_to(root)
            except ValueError:
                continue
            return pid, str(rel) or p.name
        return None

    def record(self, event_type: str, src: str, dest: str | None = None) -> bool:
        """Record one change. Returns True if it was written to the log."""
        path = dest if event_type == "moved" and dest else src
        if is_ignored(path):
            return False

        now = self._clock()
        key = (path, event_type)
        with self._lock:
            last = self._recent.get(key)
            if last is not None and now - last < DEBOUNCE_SECONDS:
                return False
            # Windows reports "created" then "modified" when a new file is
            # written. Treat the follow-up "modified" as part of the create.
            created = self._recent.get((path, "created"))
            if event_type == "modified" and created is not None \
                    and now - created < DEBOUNCE_SECONDS:
                return False
            self._recent[key] = now
            if len(self._recent) > 5000:  # keep memory small
                cutoff = now - DEBOUNCE_SECONDS
                self._recent = {k: t for k, t in self._recent.items() if t >= cutoff}

        match = self.project_for(path)
        project_id, rel = match if match else (None, Path(path).name)
        self.db.add_event(project_id, path, rel, event_type)
        if project_id is not None:
            with self._lock:
                self._dirty.add(project_id)
        if self.on_change:
            self.on_change()
        return True

    def take_dirty_projects(self) -> set[int]:
        """Return and clear the projects that changed since the last call."""
        with self._lock:
            dirty, self._dirty = self._dirty, set()
        return dirty


class _Handler(FileSystemEventHandler):
    def __init__(self, recorder: ChangeRecorder):
        self.recorder = recorder

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.is_directory or event.event_type not in {"created", "modified", "deleted", "moved"}:
            return
        try:
            src = event.src_path.decode() if isinstance(event.src_path, bytes) else event.src_path
            dest = event.dest_path.decode() if isinstance(event.dest_path, bytes) else event.dest_path
            self.recorder.record(event.event_type, src, dest or None)
        except Exception:  # never let one bad event stop the watcher thread
            log.exception("Failed to record file event %s", event)


class FolderWatcher:
    """Run a watchdog observer for every watched folder."""

    def __init__(self, recorder: ChangeRecorder):
        self.recorder = recorder
        self._observer: Observer | None = None
        self._watches: dict[str, object] = {}
        self._handler = _Handler(recorder)

    @property
    def running(self) -> bool:
        return self._observer is not None and self._observer.is_alive()

    def watched_paths(self) -> list[str]:
        return sorted(self._watches)

    def start(self) -> None:
        if self._observer is None:
            self._observer = Observer()
            self._observer.daemon = True
            self._observer.start()

    def sync(self, folders: list[str]) -> None:
        """Watch exactly these folders: add new ones, drop removed ones."""
        self.start()
        assert self._observer is not None
        wanted = {str(Path(f)) for f in folders if Path(f).is_dir()}
        for path in list(self._watches):
            if path not in wanted:
                self._observer.unschedule(self._watches.pop(path))
        for path in wanted - set(self._watches):
            try:
                self._watches[path] = self._observer.schedule(self._handler, path, recursive=True)
            except OSError:
                log.exception("Could not watch %s", path)
        self.recorder.reload_projects()

    def stop(self) -> None:
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=5)
            self._observer = None
            self._watches.clear()
