# Development guide

## Setup

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

## Run

```powershell
python -m helpmeai            # desktop window
python -m helpmeai --browser  # in your browser at http://127.0.0.1:8080
```

Set `HELPMEAI_HOME` to use a throwaway data folder while testing:

```powershell
$env:HELPMEAI_HOME = "$env:TEMP\helpmeai-dev"; python -m helpmeai
```

## Tests

```powershell
pytest
```

Tests never touch your real data folder (see `tests/conftest.py`). The Git
test is skipped when Git is not installed.

## Conventions

- Keep UI code in `ui/`. Logic goes in plain modules so it can be tested.
- Every module starts with a docstring that explains what it does and why.
- Anything that touches the disk or runs a process must follow
  [SAFETY.md](SAFETY.md).
- Update [ROADMAP.md](ROADMAP.md) and [../CHANGELOG.md](../CHANGELOG.md) with each step.
