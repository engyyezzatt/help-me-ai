# Roadmap

| Step | Goal | Status |
| --- | --- | --- |
| 1 | Skeleton app and folder scanner | ✅ Done |
| 2 | Live dashboard | ✅ Done |
| 3 | Indexing and "Ask about my projects" | ✅ Done |
| 4 | To-dos, follow-ups and the safety guard | ✅ Done |
| 5 | Desktop polish: launcher, icon, subscription sign-in | ✅ Done |
| 6 | Friendlier UI and the usage bar | ✅ Done |

## Step 1. Skeleton app and folder scanner ✅
Desktop window, pick folders, detect projects and Git repos, store in SQLite.
**Done when:** you can add or remove folders and see your projects listed.

## Step 2. Live dashboard ✅
Watch for file changes with `watchdog`. Show each project's file tree, a
recent activity feed, Git status and indexing progress.
**Done when:** editing a file in VS Code shows up on the dashboard within seconds.
The "indexing progress" part moves to Step 3, where the index is built; the
dashboard already shows a placeholder for it.

## Step 3. Indexing and "Ask about my projects" ✅
Parse code, Markdown, PDFs (PyMuPDF) and Word docs into chunks, search with
SQLite FTS5, and send the best matches to Claude, which answers with sources.
**Done when:** "what does the login flow do in project X?" gets a sourced answer.
Built with a local tool loop: Claude gets four read-only tools (list projects,
search, list folder, read file) that run on your PC, instead of receiving whole
projects.

## Step 4. To-dos, follow-ups and the safety guard ✅
Claude suggests tasks and improvements per project. You approve, edit or
dismiss them, and can copy any task as a ready-made Claude Code prompt.
**Done when:** every project has a to-do list you control, and the app has no
code path that writes to project folders.

## Step 6. Friendlier UI and the usage bar ✅
Sidebar navigation, a greeting and plain-language summary, colourful tiles,
friendlier project cards and activity timeline, chat bubbles, Sign in to
Claude from the app, and tokens per question, context used and plan limit.

## Ideas for later
- Daily summary: what changed in each project since yesterday, and what's next.
- Smarter "meaning" search (embeddings) if keyword search falls short.
- Package as a Windows installer (one-click start, tray icon).
- Due dates and reminders for tasks.
