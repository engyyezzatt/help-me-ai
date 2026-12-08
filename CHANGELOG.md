# Changelog

## 0.3.0 (Step 3)
- Search index: code, text, Markdown, PDF (PyMuPDF) and Word (built-in zip/XML reader)
  files are split into line-numbered chunks and stored in SQLite FTS5.
  Indexing is incremental and runs on a background thread.
- The index follows file changes: changed projects are re-indexed automatically.
- Dashboard: "Indexed files" tile, indexing progress, and per-project counts.
- New **Ask** page: chat with Claude (Opus 5.5 by default) using four read-only
  tools. Answers list the files they came from and the steps taken.
- Settings dialog for the API key, model and effort (or use `ant auth login`).
- Build output folders such as `*.egg-info` are skipped everywhere.

## 0.2.0 (Step 2)
- Live file watching with `watchdog`: created, modified, deleted and moved
  files are logged within seconds. Editor temp files and ignored folders are
  filtered out, and bursts are debounced.
- Dashboard: summary tiles (projects, Git repos, changes today, uncommitted
  files), watching indicator, and a recent activity feed.
- Project page: file tree, uncommitted Git changes, and per-project activity.
- Git status and file counts refresh automatically for projects that change.
- Rescans keep project ids, so activity history is preserved.
- Activity older than 30 days is pruned on start.

## 0.1.0 (Step 1)
- Desktop window built with NiceGUI native mode.
- Add and remove watched folders (system folder picker).
- Project detection by marker files, with Git branch, last commit and
  uncommitted file count.
- SQLite storage in the app data folder.
- Read-only Git allowlist and safety tests.
