"""The safety guard: prove the app can't change your project folders.

Two kinds of check:

1. **Static:** read every module's source and fail if it contains a call that
   could write, delete, move or run something, unless that module is on the
   short allowlist below (each entry says why it is safe).
2. **End to end:** run the whole app flow (scan, watch, index, ask Claude
   with a fake client, suggest and manage tasks) and check that every file in
   the watched folder is byte-for-byte unchanged.

If you add code that legitimately needs one of these calls, add it to the
allowlist with a reason and update docs/SAFETY.md.
"""

from __future__ import annotations

import ast
import hashlib
from pathlib import Path
from types import SimpleNamespace

import helpmeai
from helpmeai.assistant.chat import Assistant
from helpmeai.config import Settings
from helpmeai.db import Database
from helpmeai.service import WorkspaceService

SRC = Path(helpmeai.__file__).parent

# Method names that write, delete or move files.
WRITE_METHODS = {"write_text", "write_bytes", "unlink", "rmdir", "rename", "touch",
                 "mkdir", "symlink_to", "hardlink_to", "chmod"}
# Module functions that write, delete, move or run things.
DANGEROUS_FUNCS = {
    "os": {"remove", "unlink", "rmdir", "removedirs", "rename", "renames", "replace",
           "makedirs", "mkdir", "system", "popen", "chmod", "truncate", "startfile",
           "execv", "execve", "spawnv", "spawnl"},
    "shutil": None,      # everything in shutil copies, moves or deletes
    "subprocess": None,  # everything in subprocess runs a program
}

# module (relative to src/helpmeai) -> calls it may make, and why that is safe.
ALLOWLIST = {
    "config.py": {"mkdir", "write_text"},       # creates/writes the app's own data folder only
    "__main__.py": {"mkdir", "open-for-writing"},  # the log file in the app data folder (pythonw only)
    # only git rev-parse/log/status (READ_ONLY_COMMANDS); shutil.which just finds git on PATH
    "git_info.py": {"subprocess.run", "shutil.which"},
    # runs only the app's bundled Claude Code with ALLOWED_COMMANDS:
    # `auth status --json` (read-only) and `auth login --claudeai` (sign-in window)
    "assistant/claude_login.py": {"subprocess.run", "subprocess.Popen"},
}
# Modules that may import subprocess or shutil (each is on the allowlist above).
PROCESS_MODULES = {"git_info.py", "assistant/claude_login.py"}


def call_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Attribute):
        if isinstance(func.value, ast.Name) and func.value.id in DANGEROUS_FUNCS:
            allowed = DANGEROUS_FUNCS[func.value.id]
            if allowed is None or func.attr in allowed:
                return f"{func.value.id}.{func.attr}"
            return None
        if func.attr in WRITE_METHODS:
            return func.attr
    if isinstance(func, ast.Name) and func.id == "open":
        mode = node.args[1] if len(node.args) > 1 else next(
            (k.value for k in node.keywords if k.arg == "mode"), None)
        if isinstance(mode, ast.Constant) and set(str(mode.value)) & set("wax+"):
            return "open-for-writing"
        if mode is not None and not isinstance(mode, ast.Constant):
            return "open-with-unknown-mode"
    return None


def test_no_unexpected_write_or_exec_calls():
    problems = []
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC).as_posix()
        allowed = ALLOWLIST.get(rel, set())
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                name = call_name(node)
                if name and name not in allowed:
                    problems.append(f"{rel}:{node.lineno} calls {name}")
    assert not problems, "Possible writes/execution found:\n" + "\n".join(problems)


def test_no_dangerous_imports():
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names] + [getattr(node, "module", None) or ""]
                if "shutil" in names or "subprocess" in names:
                    assert rel in PROCESS_MODULES, f"{rel} imports subprocess"


def snapshot(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def test_full_workflow_leaves_watched_folder_untouched(tmp_path):
    root = tmp_path / "work" / "shop"
    (root / "src").mkdir(parents=True)
    (root / "pyproject.toml").write_text("[project]\nname='shop'\n")
    (root / "src" / "app.py").write_text("def main():\n    return 'hi'\n")
    (root / "notes.md").write_text("# TODO\n- add tests\n")
    before = snapshot(tmp_path / "work")

    service = WorkspaceService(Database(tmp_path / "app.db"))
    service.add_folder(tmp_path / "work")
    service.start_watching()
    try:
        assert service.indexer.wait_idle()
        project = service.projects()[0]

        # Claude (fake) reads a file, proposes a task, then answers.
        responses = [
            SimpleNamespace(stop_reason="tool_use", content=[
                SimpleNamespace(type="tool_use", id="1", name="read_file",
                                input={"path": str(root / "src" / "app.py"), "start_line": 1}),
                SimpleNamespace(type="tool_use", id="2", name="propose_task",
                                input={"project_id": project.id, "title": "Add tests",
                                       "details": "No tests yet.", "kind": "improvement",
                                       "priority": "high", "files": [str(root / "src" / "app.py")]}),
            ]),
            SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Done.")]),
        ]
        client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(
            create=lambda **kw: responses.pop(0))))
        reply, new = service.suggest_tasks(
            project.id, assistant=Assistant(service.tools, Settings(), client=client))
        assert not reply.error and [t.title for t in new] == ["Add tests"]

        task = service.update_task(new[0].id, status="todo")
        assert "Add tests" in service.task_prompt(task.id)
        service.update_task(task.id, status="done")
        service.rescan_all()
        service.refresh_dirty_projects()
    finally:
        service.stop_watching()

    assert snapshot(tmp_path / "work") == before
