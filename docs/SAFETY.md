# Safety: the read-only promise

Help Me AI must never change your files or run arbitrary code without your
approval. Changes are your job (with Claude Code); this app only reads.

## How the code keeps that promise

| Rule | Where it's enforced |
| --- | --- |
| The app writes only to its own data folder (`%APPDATA%\HelpMeAI`). | `config.py` |
| The scanner only lists folders and reads timestamps. | `scanner.py` |
| The file watcher only *receives* change notifications from the operating system. It never opens files in watched folders. | `watcher.py` |
| The file tree only lists folders. | `filetree.py` |
| Git is limited to `rev-parse`, `log` and `status`. Any other command raises `PermissionError` before a process starts. | `git_info.READ_ONLY_COMMANDS`, tested in `tests/test_git_safety.py` |
| Removing a watched folder only forgets it; files stay on disk. | `db.remove_folder`, tested in `tests/test_service.py` |
| A full scan leaves the watched folder exactly as it was. | `tests/test_service.py::test_scanning_does_not_write_to_watched_folder` |
| Watching and refreshing leave the watched folder exactly as it was. | `tests/test_service.py::test_watching_does_not_write_to_watched_folder` |

| The indexer opens files read-only and stores text only in the app database. | `indexer/parsers.py`, `indexer/index.py` |
| Claude has exactly six tools: `list_projects`, `search_files`, `list_folder`, `read_file`, `list_tasks` and `propose_task` (which only adds a suggestion to the app database). None can write to your files, delete, move or run anything. | `assistant/tools.py`, `tests/test_assistant.py::test_tool_definitions_are_read_only` |
| Claude's paths are resolved and must be inside a watched project. `..` tricks, outside paths and ignored folders (`node_modules`, `.git`, ...) are refused. | `WorkspaceTools.check_path`, `tests/test_assistant.py::test_paths_outside_projects_are_refused` |
| Each read is capped at 400 lines / 40,000 characters. | `assistant/tools.py` |
| Your API key stays on your PC (`settings.json` in the app data folder). | `config.py` |
| Tasks live in the app database. Claude's `propose_task` tool only adds a row with status `suggested`; it becomes a to-do only when you approve it. | `tasks.py`, `assistant/tools.py`, `tests/test_tasks.py` |
| **Safety guard (static):** every module is parsed, and any call that writes, deletes, moves or runs something (`write_text`, `unlink`, `os.remove`, `shutil.*`, `subprocess.*`, `open(..., "w")`, ...) fails the tests unless it is on a short, documented allowlist. | `tests/test_safety_guard.py` |
| **Safety guard (end to end):** a full run (scan, watch, index, Claude reading files and suggesting tasks, managing tasks) leaves every file in the watched folder byte-for-byte unchanged. | `tests/test_safety_guard.py::test_full_workflow_leaves_watched_folder_untouched` |

The allowlist today has four entries: `config.py` (creates and writes the app's
own data folder), `__main__.py` (the log file in the app data folder),
`git_info.py` (runs only `git rev-parse`, `log` and `status`, and uses
`shutil.which` to find git) and `assistant/claude_login.py` (runs only the
app's bundled Claude Code with `auth status --json`, which is read-only, or
`auth login --claudeai`, which opens the sign-in window; any other command
raises `PermissionError`, see `tests/test_claude_login.py`).

## Using your Claude subscription (Claude Code)

By default the app reaches Claude through Claude Code, signed in with your
Claude account (`assistant/subscription.py`). Claude Code normally has
powerful tools, so the app locks it down:

| Lock | Setting |
| --- | --- |
| Every built-in Claude Code tool is turned off (no Bash, Write, Edit, Read, web access, ...). | `tools=[]` |
| The built-ins are also blocked by name, as a second lock. | `disallowed_tools=BLOCKED_BUILTINS` |
| The only tools are the app's own six, served in-process: list projects, search, list folder, read file, list tasks, propose task. | `mcp_servers`, `allowed_tools` |
| Anything not pre-approved is denied; nothing waits on a permission prompt. | `permission_mode="dontAsk"` |
| Your own Claude Code settings, hooks, plugins and CLAUDE.md files are ignored. | `setting_sources=[]` |
| It runs from the app data folder, not inside a project. | `cwd` |

These are checked by `tests/test_subscription.py::test_options_are_locked_down`.
Claude Code keeps its own conversation history under your user profile
(`.claude`), outside your project folders.

## What is sent to Claude

When you ask a question, the Claude API receives your question, the
conversation so far, and the results of the tools Claude chose to run: lists of
projects and folders, matching passages, and the files it read. Nothing is
sent until you ask, and whole projects are never uploaded.

## Rules for future changes

- **Suggested changes** become to-do items. You approve, edit or dismiss them,
  and hand them to Claude Code yourself.
- **Anything new that touches the disk or runs a process** must be added to
  this document, to the allowlist in `tests/test_safety_guard.py` with a
  reason, and covered by a test before it is merged.
