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

## Rules for future steps

- **Claude tools (Step 3 and 4)** will only be able to list, search and read
  files inside watched folders. There will be no write, delete or shell tool.
- **Suggested changes** become to-do items. You approve, edit or dismiss them,
  and hand them to Claude Code yourself.
- **Anything new that touches the disk or runs a process** must be added to
  this document and covered by a test before it is merged.
