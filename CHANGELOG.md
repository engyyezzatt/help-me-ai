# Changelog

## 0.6.0
- **Friendlier UI:** a sidebar with Home, Tasks and Ask Claude, your watched
  folders and a Claude panel; a greeting with a plain-language summary and
  quick actions; colourful tiles; project cards with avatars and a clear Git
  status line; a "What changed" timeline grouped by day; chat bubbles and
  example question cards on Ask; a one-click dark mode switch.
- **Usage bar:** each answer shows the tokens it used. Under the chat box:
  last question's tokens, conversation context used (of 1M), and your Claude
  plan's 5-hour or weekly limit with its reset time when Claude Code reports
  it. The sidebar shows the session total. Suggest tasks shows its tokens too.
- **Sign in to Claude from the app:** the sidebar shows whether Claude is
  connected and has a Sign in button (runs the bundled `claude auth login
  --claudeai`).

## 0.5.1
- Fix `Sign in to Claude.bat` failing with "'.venv\Scripts\python.exe" -c "from' is not
  recognized": cmd strips quotes inside `for /f`, so the .bat now calls
  `python -m helpmeai.claude_path`, which needs no quotes.

## 0.5.0
- **Use your Claude subscription:** Ask and task suggestions now run through
  Claude Code (bundled via `claude-agent-sdk`) signed in with your Claude
  account. No API key needed. Claude Code's own tools are switched off; Claude
  only gets the app's read-only tools. API keys remain an option in Settings.
- **Launchers:** `Start Help Me AI.bat` (first-run setup, then opens with no
  console window), `Sign in to Claude.bat`, and `Create desktop shortcut.bat`.
- **App icon** for the window, taskbar and browser tab, with its own taskbar
  button on Windows.
- **UI refresh:** new font and colours, softer cards, pill navigation, tile
  icons, hover effects, and a dark mode (Settings).
- Errors under `pythonw` go to `%APPDATA%\HelpMeAI\logs\helpmeai.log`.

## 0.4.0 (Step 4)
- Tasks: a to-do board per project and across all projects (To do, In
  progress, Done), with kinds (task, improvement, bug, follow-up), priorities,
  details and related files. Add, edit, move, dismiss and delete.
- "Suggest tasks with Claude": Claude reviews a project (recent activity,
  uncommitted changes, code and docs) and proposes tasks, which wait for your
  approval. The Ask chat can suggest tasks too.
- "Claude Code prompt" on every task: a ready-to-paste prompt for Claude Code.
- Tasks tab on each project page, a Tasks badge for suggestions waiting, and an
  "Open tasks" dashboard tile.
- Safety guard tests: a static scan of the codebase for write, delete and run
  calls, and an end-to-end check that a full workflow leaves watched folders
  byte-for-byte unchanged.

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
