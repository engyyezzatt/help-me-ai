# Architecture

## Overview

Help Me AI is a single Python application. The window is drawn by
[NiceGUI](https://nicegui.io) in *native mode*, which shows a web-based UI in
a real desktop window (through `pywebview`). All logic runs locally in Python.

```
┌─────────────── UI (src/helpmeai/ui/app.py) ───────────────┐
│  Header · Watched folders drawer · Project cards          │
└──────────────────────────┬────────────────────────────────┘
                           │ calls
┌──────────────────────────▼────────────────────────────────┐
│  WorkspaceService (service.py)                            │
│  add / remove / rescan folders, list projects             │
└───────┬──────────────────────────────────────┬────────────┘
        │ scans with                           │ stores in
┌───────▼─────────────┐                ┌───────▼────────────┐
│ scanner.py          │                │ db.py (SQLite)     │
│  find projects      │                │  watched_folders   │
│  count files        │                │  projects          │
│ git_info.py         │                └────────────────────┘
│  read-only git      │
└─────────────────────┘
```

## Modules

| Module | Responsibility |
| --- | --- |
| `__main__.py` | Command-line entry point (`python -m helpmeai [--browser]`). |
| `config.py` | Location of the app data folder and database. |
| `scanner.py` | Walks a watched folder, detects projects by marker files, counts files. |
| `git_info.py` | Reads branch, last commit and uncommitted changes using an allowlist of read-only git commands. |
| `db.py` | SQLite schema and queries. |
| `service.py` | App logic used by the UI. No UI code, so it is easy to test. |
| `ui/app.py` | The NiceGUI page and its components. |

## How a project is detected

A folder is a project if it contains a marker such as `.git`,
`pyproject.toml`, `requirements.txt`, `package.json`, `*.csproj`, `go.mod`
or `Cargo.toml` (full list in `scanner.PROJECT_MARKERS`). The scanner:

1. looks at most 4 levels below the watched folder,
2. skips noisy folders such as `node_modules`, `.venv` and `build`,
3. stops at the first project it finds on each branch, so sub-packages of a
   repo are not listed separately,
4. treats the watched folder itself as a project if nothing else is found.

## Data model

`watched_folders(id, path, added_at)`

`projects(id, folder_id, path, name, kinds, is_git, git_branch,
git_last_commit_msg, git_last_commit_at, git_changed_files, file_count,
last_modified, scanned_at)`

Each rescan of a folder replaces that folder's project rows. Removing a
watched folder deletes its rows (via `ON DELETE CASCADE`) but never touches
the files on disk.

## Threading

Scanning can take a few seconds on big folders, so the UI runs it with
`nicegui.run.io_bound`, which uses a worker thread. The SQLite connection is
opened with `check_same_thread=False` for this reason.

## Planned additions

See [ROADMAP.md](ROADMAP.md). In short: a `watcher.py` (file change events),
an `indexer/` package (parsers and full-text search), a `claude/` package
(read-only tools and chat), and a `tasks` table for to-dos.
