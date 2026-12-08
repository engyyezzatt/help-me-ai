# Help Me AI

A friendly desktop assistant that keeps an eye on your project folders and
helps you follow up on them with Claude. It **reads** your work and helps you
plan; you keep using Claude Code to make changes.

![Home](docs/images/home-v0.6.png)

## What it does

- Pick one or more folders to watch.
- Finds the projects inside them (Python, Node.js, .NET, Go, Rust, Java and more)
  and any Git repositories.
- **Home page:** a greeting and a plain-language summary of your day, quick
  actions, colourful summary tiles, project cards (with a clear "Everything is
  committed" or "3 files not committed yet" line) and a timeline of what
  changed, updated within a couple of seconds of you saving a file.
- Shows each project's type, file count, last change, Git branch, last commit
  and number of uncommitted files, kept up to date as you work.
- **Project page:** click a project to see its file tree, the list of
  uncommitted Git changes, and its own activity history.
- **Search index:** reads code, text, Markdown, PDF and Word files into a
  local full-text index, kept up to date as files change. The dashboard shows
  indexing progress and how many files are indexed.
- **Ask Claude:** chat with Claude about your work. Claude searches and reads
  your files (read-only) and lists the files the answer came from.
- **Usage bar:** every answer shows how many tokens it used. Under the chat box
  you see the last question's tokens, how full the conversation's context is,
  and (with a subscription) how much of your plan's 5-hour or weekly limit is
  used and when it resets. The sidebar keeps a running total for the session.
- **Tasks:** a to-do board per project (To do, In progress, Done) for tasks,
  improvements, bugs and follow-ups. Click **Suggest tasks with Claude** and
  Claude reviews the project and proposes tasks; they wait as suggestions
  until you approve, edit or dismiss them. Claude can also suggest tasks from
  the Ask chat.
- **Hand off to Claude Code:** every task has a **Claude Code prompt** button
  that builds a ready-to-paste prompt (project, task, details, related files).
- Remembers your folders and the last 30 days of activity between runs.

![Tasks](docs/images/tasks-step4.png)
- **Never changes your files or runs code.** A safety test checks the whole
  codebase for write, delete and run calls on every test run. See
  [docs/SAFETY.md](docs/SAFETY.md).

See [docs/ROADMAP.md](docs/ROADMAP.md) for what is coming next.

## Quick start (Windows)

You need **Python 3.11 or newer** (tick "Add python.exe to PATH" when installing)
and, for Git details, **Git for Windows**.

1. Get the code: `git clone https://github.com/engyyezzatt/help-me-ai.git`
   (or use the existing folder, e.g. `G:\Help_Me_Project`).
2. Double-click **`Start Help Me AI.bat`**. The first time it sets everything
   up (a few minutes); after that the app opens in a couple of seconds with no
   console window, and with its own icon in the taskbar.
3. Click **Sign in to Claude** in the app's sidebar (or double-click
   **`Sign in to Claude.bat`**) once and sign in with your Claude account in
   the browser. This lets **Ask** and **Suggest tasks with Claude**
   use your Claude subscription. No API key needed.
4. Optional: double-click **`Create desktop shortcut.bat`** for a "Help Me AI"
   icon on your desktop. Right-click the app in the taskbar and choose
   **Pin to taskbar** to keep it there.

In the app, click **Add folder** and choose a folder that holds your projects.

### Connecting Claude

By default the app uses **your Claude subscription** (Pro or Max) through
Claude Code, which comes bundled with the app. Usage counts against your Claude
plan, the same as using Claude Code yourself. This is for your personal use:
if you ever share the app with other people, switch it to API keys, because
Anthropic doesn't allow apps given to others to use claude.ai sign-in.

Prefer an API key? Open **Settings** (bottom of the sidebar), choose **An Anthropic API
key**, and paste a key from [platform.claude.com](https://platform.claude.com).

The default model is Claude Opus 5.5; Sonnet 5.5 and Haiku 5.5 are faster
choices in Settings. Only the passages Claude asks to search or read are sent,
never whole projects. The moon button next to Settings switches **dark mode**.

![Ask Claude with the usage bar](docs/images/ask-v0.6.png)

### From a terminal

```powershell
cd G:\Help_Me_Project
.venv\Scripts\python.exe -m helpmeai            # desktop window
.venv\Scripts\python.exe -m helpmeai --browser  # in your browser (debugging)
```

To update later: `git pull`, then `.venv\Scripts\python.exe -m pip install -e .`

## Where your data lives

The app keeps its own database, settings and logs in `%APPDATA%\HelpMeAI`.
Nothing is written inside the folders you watch. Delete that folder to reset the app.
If the app doesn't open, look in `%APPDATA%\HelpMeAI\logs\helpmeai.log`.

## Documentation

| Document | What's in it |
| --- | --- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the code is organised and how data flows |
| [docs/SAFETY.md](docs/SAFETY.md) | The read-only promise and how the code enforces it |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Setting up, running tests, coding conventions |
| [docs/ROADMAP.md](docs/ROADMAP.md) | The 4-step plan and its status |
| [CHANGELOG.md](CHANGELOG.md) | What changed in each version |
