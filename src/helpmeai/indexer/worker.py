"""Keep the search index up to date in the background.

``IndexWorker`` owns one daemon thread and a queue of project ids. Anything
can ask for a project to be (re)indexed with ``enqueue``; repeated requests
for the same project collapse into one. The UI reads ``status`` to show
progress on the dashboard.
"""

from __future__ import annotations

import logging
import queue
import threading
from dataclasses import dataclass, field
from typing import Callable

from ..db import Database
from .index import SearchIndex

log = logging.getLogger(__name__)


@dataclass
class IndexStatus:
    state: str = "idle"          # idle | indexing
    project: str | None = None   # name of the project being indexed
    done: int = 0
    total: int = 0
    queued: int = 0
    last_error: str | None = None
    finished: set[int] = field(default_factory=set)  # project ids indexed at least once


class IndexWorker:
    def __init__(self, db: Database, index: SearchIndex,
                 on_change: Callable[[], None] | None = None):
        self.db = db
        self.index = index
        self.on_change = on_change
        self.status = IndexStatus()
        self._queue: queue.Queue[int | None] = queue.Queue()
        self._pending: set[int] = set()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="index-worker", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        if self._thread and self._thread.is_alive():
            self._queue.put(None)
            self._thread.join(timeout=5)
        self._thread = None

    def enqueue(self, project_id: int) -> None:
        with self._lock:
            if project_id in self._pending:
                return
            self._pending.add(project_id)
            self.status.queued = len(self._pending)
        self._queue.put(project_id)

    def run_once(self, project_id: int) -> int:
        """Index one project on the calling thread (used by tests and the worker)."""
        project = self.db.get_project(project_id)
        if project is None:
            return 0

        def progress(done: int, total: int) -> None:
            self.status.done, self.status.total = done, total

        self.status.state, self.status.project = "indexing", project.name
        self.status.done = self.status.total = 0
        try:
            changed = self.index.index_project(project, progress)
            self.status.finished.add(project_id)
            return changed
        finally:
            self.status.state, self.status.project = "idle", None
            if self.on_change:
                self.on_change()

    def wait_idle(self, timeout: float = 30) -> bool:
        """Block until the queue is empty (for tests)."""
        import time
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._lock:
                if not self._pending and self.status.state == "idle":
                    return True
            time.sleep(0.05)
        return False

    def _run(self) -> None:
        while True:
            project_id = self._queue.get()
            if project_id is None:
                return
            try:
                self.run_once(project_id)
            except Exception as exc:
                log.exception("Indexing failed for project %s", project_id)
                self.status.last_error = f"{type(exc).__name__}: {exc}"
            finally:
                with self._lock:
                    self._pending.discard(project_id)
                    self.status.queued = len(self._pending)
