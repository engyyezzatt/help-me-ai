from types import SimpleNamespace

import pytest

from helpmeai.assistant.chat import Assistant
from helpmeai.assistant.tools import TOOL_DEFINITIONS, ToolError, WorkspaceTools
from helpmeai.config import Settings
from helpmeai.db import Database
from helpmeai.indexer.index import SearchIndex
from helpmeai.service import WorkspaceService


@pytest.fixture
def tools(tmp_path):
    root = tmp_path / "work" / "shop"
    (root / "src").mkdir(parents=True)
    (root / "node_modules" / "x").mkdir(parents=True)
    (root / "package.json").write_text("{}")
    (root / "src" / "cart.js").write_text("\n".join(f"// line {i}" for i in range(1, 501)))
    (tmp_path / "secret.txt").write_text("outside")
    db = Database(tmp_path / "t.db")
    service = WorkspaceService(db)
    service.add_folder(tmp_path / "work")
    index = SearchIndex(db)
    index.index_project(service.projects()[0])
    return WorkspaceTools(db, index), root, tmp_path


# ---- tools ----------------------------------------------------------------------

def test_tool_definitions_are_read_only():
    names = {t["name"] for t in TOOL_DEFINITIONS}
    assert names == {"list_projects", "search_files", "list_folder", "read_file",
                     "list_tasks", "propose_task"}


def test_read_file_pages_with_line_numbers(tools):
    t, root, _ = tools
    out = t.run("read_file", {"path": str(root / "src" / "cart.js"), "start_line": 1})
    assert out.splitlines()[0].strip() == "1  // line 1"
    assert out.endswith("[lines 1-400 of 500]")
    out2 = t.run("read_file", {"path": str(root / "src" / "cart.js"), "start_line": 401})
    assert out2.endswith("[lines 401-500 of 500]")


@pytest.mark.parametrize("make_path", [
    lambda root, tmp: tmp / "secret.txt",                       # outside
    lambda root, tmp: root / ".." / ".." / "secret.txt",        # .. escape
    lambda root, tmp: root / "node_modules" / "x",              # ignored folder
])
def test_paths_outside_projects_are_refused(tools, make_path):
    t, root, tmp = tools
    with pytest.raises(ToolError):
        t.run("read_file", {"path": str(make_path(root, tmp)), "start_line": 1})


def test_list_folder_and_projects(tools):
    t, root, _ = tools
    listing = t.run("list_folder", {"path": str(root)})
    assert "src/" in listing and "node_modules" not in listing
    assert '"name": "shop"' in t.run("list_projects", {})


def test_search_tool(tools):
    t, root, _ = tools
    out = t.run("search_files", {"query": "line", "project_id": 0})
    assert "cart.js" in out and f"path: {root / 'src' / 'cart.js'}" in out


def test_unknown_tool(tools):
    t, _, _ = tools
    with pytest.raises(ToolError):
        t.run("delete_file", {"path": "x"})


# ---- conversation loop with a fake Claude ---------------------------------------

def block(**kw):
    return SimpleNamespace(**kw)


class FakeClient:
    """Plays back scripted responses and records each request."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.responses.pop(0)


def test_tool_loop_returns_answer_and_sources(tools):
    t, root, _ = tools
    path = str(root / "src" / "cart.js")
    client = FakeClient([
        block(stop_reason="tool_use", content=[
            block(type="thinking", thinking=""),
            block(type="tool_use", id="t1", name="read_file", input={"path": path, "start_line": 1}),
        ]),
        block(stop_reason="end_turn", content=[block(type="text", text="cart.js has 500 lines.")]),
    ])
    a = Assistant(t, Settings(), client=client)
    steps = []
    reply = a.ask("How long is cart.js?", on_step=steps.append)

    assert reply.text == "cart.js has 500 lines." and not reply.error
    assert [s.path for s in reply.sources] == [path]
    assert steps == [f"Read {path}"]
    # The tool result went back in the second request, with the thinking block preserved.
    second = client.requests[1]["messages"]
    assert second[1]["content"][0].type == "thinking"
    assert second[2]["content"][0]["tool_use_id"] == "t1"
    assert "// line 1" in second[2]["content"][0]["content"]
    # Default model gets the refusal fallback.
    assert client.requests[0]["model"] == "claude-opus-5-5"
    assert client.requests[0]["fallbacks"] == "default"


def test_tool_error_is_sent_back_not_raised(tools):
    t, _, tmp = tools
    client = FakeClient([
        block(stop_reason="tool_use", content=[
            block(type="tool_use", id="t1", name="read_file",
                  input={"path": str(tmp / "secret.txt"), "start_line": 1}),
        ]),
        block(stop_reason="end_turn", content=[block(type="text", text="I can't read that.")]),
    ])
    reply = Assistant(t, Settings(), client=client).ask("read the secret")
    result = client.requests[1]["messages"][2]["content"][0]
    assert result["is_error"] is True and "outside" in result["content"]
    assert reply.sources == []


def test_refusal_rolls_back_history(tools):
    t, _, _ = tools
    client = FakeClient([block(stop_reason="refusal", content=[])])
    a = Assistant(t, Settings(), client=client)
    reply = a.ask("something")
    assert reply.error and a.messages == []


def test_missing_credentials_message(tools):
    t, _, _ = tools

    def boom(**kwargs):
        raise TypeError("Could not resolve authentication method. Expected one of api_key")

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=boom)))
    reply = Assistant(t, Settings(), client=client).ask("hi")
    assert reply.error and "Settings" in reply.text


def test_other_models_skip_fallbacks(tools):
    t, _, _ = tools
    client = FakeClient([block(stop_reason="end_turn", content=[block(type="text", text="ok")])])
    Assistant(t, Settings(model="claude-haiku-5-5"), client=client).ask("hi")
    assert "fallbacks" not in client.requests[0]
