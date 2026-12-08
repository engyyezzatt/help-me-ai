"""Find projects inside the folders the user chose to watch.

How detection works:

1. Walk each watched folder, skipping noisy folders such as
   ``node_modules`` or ``.venv`` (see ``is_ignored_dir``).
2. A folder is a *project* if it contains a marker file such as
   ``.git``, ``pyproject.toml`` or ``package.json`` (see ``PROJECT_MARKERS``).
3. Once a project is found, the scanner does not look for more projects
   inside it, so a repo's sub-packages are not listed separately.
4. If a watched folder contains no projects at all, the folder itself is
   treated as one project, so nothing you added disappears.

The scanner only reads folder listings and file timestamps. It never opens
files for writing.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .git_info import GitInfo, is_git_repo, read_git_info

# Folders that are never worth scanning.
IGNORED_DIRS = frozenset({
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",
    "env", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".idea",
    ".vscode", "dist", "build", "target", "bin", "obj", ".next", ".nuxt",
    "coverage", ".gradle", ".terraform",
})

# Folder name endings that are build output (e.g. ``helpmeai.egg-info``).
IGNORED_DIR_SUFFIXES = (".egg-info",)


def is_ignored_dir(name: str) -> bool:
    """Return True for folders that are never worth scanning or indexing."""
    return name in IGNORED_DIRS or name.endswith(IGNORED_DIR_SUFFIXES)


# File or folder names that mark a project, and the kind they suggest.
PROJECT_MARKERS: dict[str, str] = {
    "pyproject.toml": "Python",
    "setup.py": "Python",
    "requirements.txt": "Python",
    "Pipfile": "Python",
    "package.json": "Node.js",
    "Cargo.toml": "Rust",
    "go.mod": "Go",
    "pom.xml": "Java",
    "build.gradle": "Java",
    "build.gradle.kts": "Kotlin",
    "composer.json": "PHP",
    "Gemfile": "Ruby",
    "pubspec.yaml": "Dart/Flutter",
    "CMakeLists.txt": "C/C++",
}
# Extensions that mark a project (checked when no file name matched).
PROJECT_MARKER_EXTENSIONS: dict[str, str] = {
    ".sln": ".NET",
    ".csproj": ".NET",
}

MAX_DEPTH = 4  # how deep below a watched folder to look for projects
MAX_FILES_COUNTED = 50_000  # stop counting files in huge folders


@dataclass
class ProjectInfo:
    """What the scanner learned about one project."""

    path: Path
    name: str
    kinds: list[str] = field(default_factory=list)
    is_git: bool = False
    git: GitInfo | None = None
    file_count: int = 0
    last_modified: str | None = None  # ISO 8601, newest file change


def detect_kinds(folder: Path) -> list[str]:
    """Return the project kinds suggested by marker files in ``folder``.

    An empty list means the folder is not a project. A Git repo with no
    other markers is reported as ``["Git"]``.
    """
    try:
        names = {entry.name for entry in os.scandir(folder)}
    except OSError:
        return []

    kinds: list[str] = []
    for marker, kind in PROJECT_MARKERS.items():
        if marker in names and kind not in kinds:
            kinds.append(kind)
    for name in names:
        kind = PROJECT_MARKER_EXTENSIONS.get(Path(name).suffix.lower())
        if kind and kind not in kinds:
            kinds.append(kind)
    if not kinds and ".git" in names:
        kinds.append("Git")
    return kinds


def find_project_folders(root: Path, max_depth: int = MAX_DEPTH) -> list[tuple[Path, list[str]]]:
    """Return ``(folder, kinds)`` for every project under ``root``."""
    found: list[tuple[Path, list[str]]] = []

    def walk(folder: Path, depth: int) -> None:
        kinds = detect_kinds(folder)
        if kinds:
            found.append((folder, kinds))
            return  # don't look for nested projects
        if depth >= max_depth:
            return
        try:
            subdirs = sorted(
                (Path(e.path) for e in os.scandir(folder)
                 if e.is_dir(follow_symlinks=False)
                 and not is_ignored_dir(e.name)
                 and not e.name.startswith(".")),
                key=lambda p: p.name.lower(),
            )
        except OSError:
            return
        for sub in subdirs:
            walk(sub, depth + 1)

    walk(root, 0)
    if not found and root.is_dir():
        found.append((root, ["Folder"]))
    return found


def summarize_files(folder: Path) -> tuple[int, str | None]:
    """Count files in ``folder`` and find the newest modification time."""
    count = 0
    newest = 0.0
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = [d for d in dirnames if not is_ignored_dir(d)]
        for name in filenames:
            count += 1
            try:
                mtime = os.stat(os.path.join(dirpath, name)).st_mtime
            except OSError:
                continue
            newest = max(newest, mtime)
            if count >= MAX_FILES_COUNTED:
                break
        if count >= MAX_FILES_COUNTED:
            break
    last = (
        datetime.fromtimestamp(newest, tz=timezone.utc).isoformat(timespec="seconds")
        if newest else None
    )
    return count, last


def scan_folder(root: Path) -> list[ProjectInfo]:
    """Scan one watched folder and return details of every project in it."""
    root = root.resolve()
    projects: list[ProjectInfo] = []
    for folder, kinds in find_project_folders(root):
        git = is_git_repo(folder)
        file_count, last_modified = summarize_files(folder)
        projects.append(ProjectInfo(
            path=folder,
            name=folder.name or str(folder),
            kinds=kinds,
            is_git=git,
            git=read_git_info(folder) if git else None,
            file_count=file_count,
            last_modified=last_modified,
        ))
    return projects
