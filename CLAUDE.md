# Notes for Claude Code

- Python 3.11+, Windows first. UI is NiceGUI native mode (`src/helpmeai/ui/app.py`).
- Run tests with `pytest`. Run the app with `python -m helpmeai --browser` when debugging.
- Read `docs/SAFETY.md` before adding anything that touches the disk, runs a
  process, or gives Claude tools. The app must stay read-only for watched folders.
- Keep logic out of `ui/` so it stays testable. Start each module with a docstring.
- Update `docs/ROADMAP.md`, `docs/ARCHITECTURE.md` and `CHANGELOG.md` when behaviour changes.
