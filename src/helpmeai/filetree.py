"""Build a project's file tree for the dashboard.

Returns plain dictionaries in the shape NiceGUI's ``ui.tree`` expects:
``{"id": ..., "label": ..., "children": [...]}``. Folders come first, then
files, both sorted by name. Ignored folders (``node_modules`` and so on) are
left out, and the tree stops after ``max_entries`` items so a huge project
can't freeze the window.
"""

from __future__ import annotations

import os
from pathlib import Path

from .scanner import is_ignored_dir

MAX_ENTRIES = 3000


def build_tree(root: Path, max_entries: int = MAX_ENTRIES) -> tuple[list[dict], bool]:
    """Return ``(nodes, truncated)`` for everything under ``root``."""
    count = 0
    truncated = False

    def walk(folder: Path) -> list[dict]:
        nonlocal count, truncated
        try:
            entries = list(os.scandir(folder))
        except OSError:
            return []
        dirs = sorted((e for e in entries if e.is_dir(follow_symlinks=False)
                       and not is_ignored_dir(e.name)), key=lambda e: e.name.lower())
        files = sorted((e for e in entries if e.is_file(follow_symlinks=False)),
                       key=lambda e: e.name.lower())
        nodes: list[dict] = []
        for e in [*dirs, *files]:
            if count >= max_entries:
                truncated = True
                break
            count += 1
            node: dict = {"id": e.path, "label": e.name}
            if e.is_dir(follow_symlinks=False):
                node["icon"] = "folder"
                node["children"] = walk(Path(e.path))
            else:
                node["icon"] = "description"
            nodes.append(node)
        return nodes

    return walk(root), truncated
