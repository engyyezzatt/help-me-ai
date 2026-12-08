# Architecture

## Overview

Help Me AI is a single Python application. The window is drawn by
[NiceGUI](https://nicegui.io) in *native mode*, which shows a web-based UI in
a real desktop window (through `pywebview`). All logic runs locally in Python.

```
┌──────────────────── UI (src/helpmeai/ui/app.py) ────────────────────┐
│  Dashboard (/)              Project page (/project/{id})            │
│  stats · project cards ·    summary · file tree · git changes ·     │
│  activity feed              activity                                │
│        ▲ 2-second timer: refresh_dirty_projects() + redraw          │
└────────┼────────────────────────────────────────────────────────────┘
         │
┌────────▼──────────── WorkspaceService (service.py) ─────────────────┐
│  folders · scanning · stats · activity · git changes · version      │
└───┬───────────────┬────────────────────┬───────────────────┬────────┘
    │               │                    │                   │
┌───▼────────┐ ┌────▼───────────┐ ┌──────▼─────────┐ ┌───────▼───────┐
│ scanner.py │ │ watcher.py     │ │ db.py (SQLite) │ │ filetree.py   │
│ git_info.py│ │ watchdog →     │ │ watched_folders│ │ tree for UI   │
│ (read-only)│ │ ChangeRecorder │ │ projects       │ └───────────────┘
└────────────┘ └────────────────┘ │ file_events    │
                                  └────────────────┘
```

## Modules

| Module | Responsibility |
| --- | --- |
| `__main__.py` | Command-line entry point (`python -m helpmeai [--browser]`). |
| `config.py` | Location of the app data folder and database. |
| `scanner.py` | Walks a watched folder, detects projects by marker files, counts files. |
| `git_info.py` | Branch, last commit, uncommitted files, using an allowlist of read-only git commands. |
| `watcher.py` | `ChangeRecorder` (filtering, debouncing, project lookup, logging) and `FolderWatcher` (watchdog observer). |
| `filetree.py` | Builds the project file tree shown in the UI, capped at 3,000 items. |
| `db.py` | SQLite schema and queries. Thread-safe (one shared connection behind a lock). |
| `service.py` | App logic used by the UI. No UI code, so it is easy to test. |
| `ui/app.py` | The NiceGUI pages and components. |

## How a project is detected

A folder is a project if it contains a marker such as `.git`,
`pyproject.toml`, `requirements.txt`, `package.json`, `*.csproj`, `go.mod`
or `Cargo.toml` (full list in `scanner.PROJECT_MARKERS`). The scanner:

1. looks at most 4 levels below the watched folder,
2. skips noisy folders such as `node_modules`, `.venv` and `build`,
3. stops at the first project it finds on each branch, so sub-packages of a
   repo are not listed separately,
4. treats the watched folder itself as a project if nothing else is found.

## How live updates work

1. `FolderWatcher` runs a `watchdog` observer (a background thread) on each
   watched folder. Windows tells it about every created, modified, deleted
   or moved file.
2. `ChangeRecorder.record` drops noise (ignored folders, editor temp files
   like `~$doc.docx` or `.swp`), drops repeats of the same file and kind
   within 2 seconds, finds the owning project by the longest matching path,
   writes a row to `file_events`, marks the project *dirty*, and bumps
   `service.version`.
3. Each open page has a 2-second `ui.timer`. It calls
   `service.refresh_dirty_projects()` in a worker thread, which re-reads Git
   state and file counts only for projects that changed, then redraws the
   page's views if `service.version` moved.

Activity older than 30 days is deleted when the app starts.

## Data model

`watched_folders(id, path, added_at)`

`projects(id, folder_id, path, name, kinds, is_git, git_branch,
git_last_commit_msg, git_last_commit_at, git_changed_files, file_count,
last_modified, scanned_at)`

`file_events(id, project_id, path, rel_path, event, at)`

Rescans update projects in place (matched by path) so their ids, and their
activity history, survive. Removing a watched folder deletes its rows (via
`ON DELETE CASCADE`) but never touches the files on disk.

## Threading

Three kinds of thread touch the database: the UI event loop, NiceGUI's
worker threads (`run.io_bound` for scans and refreshes) and the watchdog
observer thread. They share one SQLite connection opened with
`check_same_thread=False`, and every `Database` method holds an `RLock`.

## Planned additions

See [ROADMAP.md](ROADMAP.md). Next: an `indexer/` package (parsers and
full-text search) and a `claude/` package (read-only tools and chat), then a
`tasks` table for to-dos.
