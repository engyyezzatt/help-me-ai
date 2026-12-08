# Help Me AI

A friendly desktop assistant that keeps an eye on your project folders and
helps you follow up on them with Claude. It **reads** your work and helps you
plan; you keep using Claude Code to make changes.

![Dashboard](docs/images/dashboard-step4.png)

## What it does

- Pick one or more folders to watch.
- Finds the projects inside them (Python, Node.js, .NET, Go, Rust, Java and more)
  and any Git repositories.
- **Live dashboard:** summary tiles, project cards and a recent activity feed
  that updates within a couple of seconds of you saving a file.
- Shows each project's type, file count, last change, Git branch, last commit
  and number of uncommitted files, kept up to date as you work.
- **Project page:** click a project to see its file tree, the list of
  uncommitted Git changes, and its own activity history.
- **Search index:** reads code, text, Markdown, PDF and Word files into a
  local full-text index, kept up to date as files change. The dashboard shows
  indexing progress and how many files are indexed.
- **Ask about my projects:** chat with Claude about your work. Claude searches
  and reads your files (read-only) and lists the files the answer came from.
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

### Connecting Claude

The **Ask** page needs access to the Claude API. Pick one:

- **Easiest:** sign in once with `ant auth login` (the Anthropic CLI). The app
  picks it up automatically.
- **Or** create an API key at [platform.claude.com](https://platform.claude.com)
  and paste it into **Settings** (the gear icon). It is stored only on your PC,
  in `%APPDATA%\HelpMeAI\settings.json`. Setting the `ANTHROPIC_API_KEY`
  environment variable also works.

The default model is Claude Opus 5.5. You can switch to Sonnet 5.5 or Haiku 5.5
in Settings to make answers faster and cheaper. Only the passages Claude asks
to search or read are sent to the API, not whole projects.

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
