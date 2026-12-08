import shutil
import subprocess
from pathlib import Path

import pytest

from helpmeai.scanner import detect_kinds, find_project_folders, scan_folder, summarize_files


def make(path: Path, *files: str) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    for f in files:
        (path / f).write_text("x")
    return path


def test_detects_python_and_node(tmp_path):
    make(tmp_path / "app", "pyproject.toml", "package.json")
    assert detect_kinds(tmp_path / "app") == ["Python", "Node.js"]


def test_detects_dotnet_by_extension(tmp_path):
    make(tmp_path / "svc", "Svc.csproj")
    assert detect_kinds(tmp_path / "svc") == [".NET"]


def test_plain_folder_is_not_a_project(tmp_path):
    make(tmp_path / "notes", "todo.txt")
    assert detect_kinds(tmp_path / "notes") == []


def test_finds_projects_and_skips_nested_and_ignored(tmp_path):
    make(tmp_path / "a", "requirements.txt")
    make(tmp_path / "a" / "sub", "package.json")  # nested: not listed separately
    make(tmp_path / "group" / "b", "go.mod")
    make(tmp_path / "node_modules" / "lib", "package.json")  # ignored
    found = {p.name: kinds for p, kinds in find_project_folders(tmp_path)}
    assert found == {"a": ["Python"], "b": ["Go"]}


def test_folder_without_projects_becomes_one_project(tmp_path):
    make(tmp_path, "readme.md")
    assert find_project_folders(tmp_path) == [(tmp_path, ["Folder"])]


def test_summarize_files_skips_ignored(tmp_path):
    make(tmp_path, "a.py", "b.py")
    make(tmp_path / ".venv", "huge.py")
    count, last = summarize_files(tmp_path)
    assert count == 2
    assert last is not None


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_scan_reads_git_state(tmp_path):
    repo = make(tmp_path / "repo", "main.py")
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    run("init", "-b", "main")
    run("-c", "user.name=t", "-c", "user.email=t@t", "add", ".")
    run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "first commit")
    (repo / "new.py").write_text("y")

    [project] = scan_folder(tmp_path)
    assert project.is_git and project.kinds == ["Git"]
    assert project.git.branch == "main"
    assert project.git.last_commit_message == "first commit"
    assert project.git.changed_files == 1
