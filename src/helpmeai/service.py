"""App logic that sits between the UI and storage.

Keeping this separate from the UI means it can be tested without opening a
window, and later steps (file watching, indexing, Claude) can reuse it.
"""

from __future__ import annotations

from pathlib import Path

from .db import Database, ProjectRow, WatchedFolder
from .scanner import scan_folder


class WorkspaceService:
    def __init__(self, db: Database):
        self.db = db

    def add_folder(self, path: str | Path) -> WatchedFolder:
        """Watch a new folder and scan it right away."""
        folder_path = Path(path).expanduser()
        if not folder_path.is_dir():
            raise ValueError(f"Not a folder: {folder_path}")
        folder = self.db.add_folder(folder_path)
        self.rescan_folder(folder)
        return folder

    def remove_folder(self, folder_id: int) -> None:
        self.db.remove_folder(folder_id)

    def rescan_folder(self, folder: WatchedFolder) -> None:
        path = Path(folder.path)
        projects = scan_folder(path) if path.is_dir() else []
        self.db.replace_projects(folder.id, projects)

    def rescan_all(self) -> None:
        for folder in self.db.list_folders():
            self.rescan_folder(folder)

    def folders(self) -> list[WatchedFolder]:
        return self.db.list_folders()

    def projects(self) -> list[ProjectRow]:
        return self.db.list_projects()
