import pytest

from helpmeai.assistant.tools import ToolError, WorkspaceTools
from helpmeai.db import Database
from helpmeai.indexer.index import SearchIndex
from helpmeai.service import WorkspaceService
from helpmeai.tasks import TaskStore, claude_code_prompt


@pytest.fixture
def service(tmp_path):
    root = tmp_path / "work" / "shop"
    root.mkdir(parents=True)
    (root / "package.json").write_text("{}")
    s = WorkspaceService(Database(tmp_path / "t.db"))
    s.add_folder(tmp_path / "work")
    return s


def test_add_update_list_and_counts(service):
    pid = service.projects()[0].id
    a = service.add_task("Write README", project_id=pid, priority="low")
    b = service.add_task("Fix login bug", project_id=pid, kind="bug", priority="high")
    service.add_task("Idea", project_id=pid, status="suggested", source="claude")
    assert [t.title for t in service.task_list(pid, ("todo",))] == ["Fix login bug", "Write README"]
    assert a.project_name == "shop"

    service.update_task(b.id, status="doing", details="Users can't sign in on Safari.")
    assert service.tasks.get(b.id).status == "doing"
    s = service.stats()
    assert (s.open_tasks, s.suggested_tasks) == (2, 1)

    service.delete_task(a.id)
    assert service.tasks.get(a.id) is None


@pytest.mark.parametrize("bad", [dict(kind="epic"), dict(priority="urgent"), dict(status="wip")])
def test_rejects_unknown_values(service, bad):
    with pytest.raises(ValueError):
        service.add_task("x", **bad)


def test_empty_title_rejected(service):
    with pytest.raises(ValueError):
        service.add_task("   ")


def test_tasks_removed_with_project(service, tmp_path):
    pid = service.projects()[0].id
    service.add_task("x", project_id=pid)
    service.remove_folder(service.folders()[0].id)
    assert service.task_list() == []


def test_claude_code_prompt(service):
    project = service.projects()[0]
    task = service.add_task("Add input validation", project_id=project.id, kind="improvement",
                            details="The signup form accepts empty emails.",
                            files=[project.path + "/src/signup.js"])
    prompt = service.task_prompt(task.id)
    assert prompt.startswith(f"Project: shop ({project.path})")
    assert "Make this improvement: Add input validation" in prompt
    assert "empty emails" in prompt and "- " + project.path + "/src/signup.js" in prompt
    assert "explain your plan" in prompt


def test_prompt_without_project(tmp_path):
    store = TaskStore(Database(tmp_path / "t.db"))
    task = store.add("General cleanup")
    assert claude_code_prompt(task, None).startswith("Do this task: General cleanup")


def test_propose_task_tool_only_creates_suggestions(service):
    tools = service.tools
    pid = service.projects()[0].id
    out = tools.run("propose_task", {"project_id": pid, "title": "Add CI", "details": "No CI.",
                                     "kind": "improvement", "priority": "medium", "files": []})
    assert "Saved suggestion" in out
    [task] = service.task_list(pid)
    assert (task.status, task.source) == ("suggested", "claude")
    assert "[suggested]" in tools.run("list_tasks", {"project_id": 0})
    with pytest.raises(ToolError):
        tools.run("propose_task", {"project_id": 999, "title": "x", "details": "", "kind": "task",
                                   "priority": "low", "files": []})
