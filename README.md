# Help Me AI

A friendly desktop assistant that keeps an eye on your project folders and
helps you follow up on them with Claude. It **reads** your work and helps you
plan; you keep using Claude Code to make changes.

![Dashboard](docs/images/dashboard-step2.png)

## What it does today (Steps 1 and 2)

- Pick one or more folders to watch.
- Finds the projects inside them (Python, Node.js, .NET, Go, Rust, Java and more)
  and any Git repositories.
- **Live dashboard:** summary tiles, project cards and a recent activity feed
  that updates within a couple of seconds of you saving a file.
- Shows each project's type, file count, last change, Git branch, last commit
  and number of uncommitted files, kept up to date as you work.
- **Project page:** click a project to see its file tree, the list of
  uncommitted Git changes, and its own activity history.
- Remembers your folders and the last 30 days of activity between runs.
- Never changes your files. See [docs/SAFETY.md](docs/SAFETY.md).

See [docs/ROADMAP.md](docs/ROADMAP.md) for what is coming next.

## Quick start (Windows)

You need **Python 3.11 or newer** and, for Git details, **Git for Windows**.

```powershell
git clone https://github.com/engyyezzatt/help-me-ai.git
cd help-me-ai
python -m venv .venv
.venv\Scripts\activate
pip install -e .
python -m helpmeai
```

A desktop window opens. Click **Add folder**, choose a folder that holds your
projects, and they appear on the dashboard.

To open it in your web browser instead (handy for debugging):

```powershell
python -m helpmeai --browser
```

## Where your data lives

The app keeps its own database in `%APPDATA%\HelpMeAI\helpmeai.db`. Nothing is
written inside the folders you watch. Delete that folder to reset the app.

## Documentation

| Document | What's in it |
| --- | --- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the code is organised and how data flows |
| [docs/SAFETY.md](docs/SAFETY.md) | The read-only promise and how the code enforces it |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Setting up, running tests, coding conventions |
| [docs/ROADMAP.md](docs/ROADMAP.md) | The 4-step plan and its status |
| [CHANGELOG.md](CHANGELOG.md) | What changed in each version |
