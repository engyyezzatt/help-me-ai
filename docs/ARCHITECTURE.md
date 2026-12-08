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
| `indexer/` | Parsers, chunker, FTS5 search index and the background index worker. |
| `assistant/` | Claude's read-only tools, `propose_task`, the conversation loop and the project review prompt. |
| `tasks.py` | Task storage (`TaskStore`) and `claude_code_prompt`. |
| `assistant/subscription.py` | Claude through Claude Code with the user's subscription (locked-down options). |
| `assets/` | App icon (`icon.ico`, `icon-256.png`). |
| `ui/tasks_view.py` | Task cards, edit dialog, board, suggestions and the prompt dialog. |
| `db.py` | SQLite schema and queries. Thread-safe (one shared connection behind a lock). |
| `service.py` | App logic used by the UI. No UI code, so it is easy to test. |
| `friendly.py` | Plain-language text for the UI: greeting, time ago, project health, activity grouping. |
| `assistant/usage.py` | Token usage per question (`Usage`), plan limit (`PlanLimit`) and session totals (`UsageTracker`). |
| `assistant/claude_login.py` | Checks Claude sign-in (`auth status --json`) and opens the sign-in window (`auth login --claudeai`) with the bundled Claude Code. |
| `ui/shell.py` | Theme (CSS, dark mode), sidebar navigation, watched folders, Claude panel and Settings. |
| `ui/usage_view.py` | The usage bar and the per-answer token line on the Ask page. |
| `ui/app.py` | The NiceGUI pages: Home, project, Tasks and Ask Claude. |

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

`indexed_files(id, project_id, path, rel_path, size, mtime, chunk_count, error)`

`chunks` (FTS5: `text, rel_path, file_id, project_id, start_line, end_line`)

`tasks(id, project_id, title, details, kind, priority, status, source, files, created_at, updated_at)`

Rescans update projects in place (matched by path) so their ids, and their
activity history, survive. Removing a watched folder deletes its rows (via
`ON DELETE CASCADE`) but never touches the files on disk.

## Threading

Three kinds of thread touch the database: the UI event loop, NiceGUI's
worker threads (`run.io_bound` for scans and refreshes) and the watchdog
observer thread. They share one SQLite connection opened with
`check_same_thread=False`, and every `Database` method holds an `RLock`.

## Search index (Step 3)

```
watched files ──► parsers.py ──► chunker.py ──► index.py (SQLite FTS5)
 (code, md,        extract text    60-line chunks     indexed_files + chunks
  pdf, docx)                       10-line overlap    BM25 search
                       ▲
          worker.py: background thread, queue of project ids
          (all projects on start, new folders, changed projects)
```

* **Parsers** read code and text as UTF-8 (max 2 MB, binary files skipped),
  PDFs with PyMuPDF (a `[page N]` line before each page) and Word files with
  Python's built-in `zipfile` + `xml.etree` (max 50 MB; no lxml, which
  Windows Application Control can block). A file that fails to parse is recorded with its
  error and doesn't stop indexing.
* **Incremental:** a file is re-read only when its size or modification time
  changed. Deleted files are dropped from the index.
* **Search** quotes each word of the query and ORs them, ranked by BM25 with
  file path matches weighted double. Quoting keeps user input from being read
  as FTS syntax.

## Ask about my projects (Step 3)

`assistant/chat.py` runs a tool loop on the Claude Messages API:

1. Send the conversation, a system prompt, and the four read-only tool
   definitions from `assistant/tools.py`.
2. If Claude responds with `tool_use`, run each tool locally and send back
   `tool_result` blocks (errors go back with `is_error`). The full assistant
   content is kept in the history, including thinking blocks.
3. Repeat until Claude answers, up to 15 rounds.

Defaults: model `claude-opus-5-5`, effort `medium`, `max_tokens` 16,000, and
the server-side refusal fallback (`fallbacks: "default"`) on models that
support it. Settings (key, model, effort) live in `settings.json`. A failed
turn is rolled back from the history so the next question starts clean.

## Two ways to reach Claude

`service.new_assistant()` returns one of two classes with the same `ask()`:

* `SubscriptionAssistant` (`assistant/subscription.py`, default): runs Claude
  Code through `claude-agent-sdk` (the Claude Code binary is bundled with the
  package), signed in with the user's Claude account via
  `Sign in to Claude.bat` (`claude auth login --claudeai`). The app's tools are
  wrapped with `@tool` and served by `create_sdk_mcp_server`; Claude Code's
  own tools are switched off (see SAFETY.md). Follow-up questions resume the
  same Claude Code session.
* `Assistant` (`assistant/chat.py`): the Claude API tool loop with an API key.

Settings (`settings.json`): `provider` (`subscription` or `api_key`),
`api_key`, `model`, `effort`, `theme`.

## Usage and the context bar

Both backends return a `Usage` with every `Reply`:

* **Subscription:** `SubscriptionAssistant` keeps the `usage` of each Claude
  Code `AssistantMessage` (one per model call, de-duplicated by message id),
  then takes the totals from the `ResultMessage` (`usage`, `model_usage`
  context window, `total_cost_usd`). Claude Code's `RateLimitEvent` becomes a
  `PlanLimit` (5-hour or weekly window, % used, reset time) when it is sent.
* **API key:** `Assistant` adds `response.usage` from each call.

`Usage.context_tokens` is the size of the conversation at the last call
(input + cache + output), shown against the model's context window (1M tokens
for Opus, Sonnet and Haiku 5.5). `service.record_usage(reply)` adds each reply
to `service.usage` (session total and latest plan limit) for the sidebar.

## Desktop launch

* `Start Help Me AI.bat` creates `.venv` and installs the app on first run,
  then starts `pythonw -m helpmeai` (no console window).
* Under `pythonw`, `__main__.py` sends output to
  `%APPDATA%\HelpMeAI\logs\helpmeai.log` and sets a Windows AppUserModelID so
  the app gets its own taskbar button. `run_app` passes `assets/icon.ico` to
  pywebview for the window and taskbar icon.
* `Create desktop shortcut.bat` makes a desktop shortcut with the same icon.

## Tasks (Step 4)

* **States:** `suggested → todo → doing → done`, or `dismissed`. Kinds:
  task, improvement, bug, follow-up. Priorities: high, medium, low.
* **Claude suggestions:** `service.suggest_tasks(project_id)` sends Claude a
  review request with the project's recent activity, uncommitted changes and
  current tasks. Claude explores with the read-only tools and calls
  `propose_task` for 3 to 6 ideas, which are saved as `suggested`. The Ask
  chat can call `propose_task` too.
* **Hand-off:** `claude_code_prompt(task, project)` builds a prompt with the
  project path and branch, the task, its details and related files, plus
  instructions to plan first, stay focused, follow conventions and test.
* **Safety guard:** `tests/test_safety_guard.py` (see SAFETY.md).

## Ideas for later

See [ROADMAP.md](ROADMAP.md).
