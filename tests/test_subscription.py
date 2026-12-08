"""The subscription (Claude Code) backend: locked down, and wired to our tools."""

import asyncio
from types import SimpleNamespace

import pytest

from helpmeai.assistant import subscription as sub
from helpmeai.assistant.tools import TOOL_DEFINITIONS
from helpmeai.config import Settings
from helpmeai.db import Database
from helpmeai.service import WorkspaceService


@pytest.fixture
def service(tmp_path):
    root = tmp_path / "work" / "shop"
    root.mkdir(parents=True)
    (root / "package.json").write_text('{"name": "shop"}')
    s = WorkspaceService(Database(tmp_path / "t.db"))
    s.add_folder(tmp_path / "work")
    return s, root


def test_options_are_locked_down(service):
    s, _ = service
    opts = sub.build_options(Settings(), sub.build_server(s.tools, lambda *a: None), None)
    assert opts.tools == []                       # every built-in tool off
    assert {"Bash", "Write", "Edit", "Read", "WebFetch"} <= set(opts.disallowed_tools)
    assert opts.permission_mode == "dontAsk"
    assert opts.setting_sources == []
    assert opts.allowed_tools == [f"mcp__helpmeai__{t['name']}" for t in TOOL_DEFINITIONS]
    assert opts.model == "claude-opus-5-5"
    assert "Help_Me" not in str(opts.cwd) and "work" not in str(opts.cwd)  # app data dir


def test_tool_handlers_call_workspace_tools(service):
    s, root = service
    calls = []
    tools = {t.name: t for t in sub.build_tools(s.tools, lambda n, a: calls.append(n))}
    out = asyncio.run(tools["read_file"].handler({"path": str(root / "package.json"), "start_line": 1}))
    assert '"name": "shop"' in out["content"][0]["text"] and "is_error" not in out
    bad = asyncio.run(tools["read_file"].handler({"path": "/etc/passwd", "start_line": 1}))
    assert bad["is_error"] is True
    assert calls == ["read_file", "read_file"]


def test_new_assistant_uses_subscription_by_default(service):
    s, _ = service
    assert isinstance(s.new_assistant(), sub.SubscriptionAssistant)


@pytest.mark.parametrize("text,status,expected", [
    ("Not logged in · Please run /login", None, "Sign in to Claude.bat"),
    ("Authentication error", 401, "Sign in to Claude.bat"),
    ("rate limited", 429, "usage limit"),
])
def test_result_errors_are_friendly(text, status, expected):
    result = SimpleNamespace(result=text, errors=[], api_error_status=status, subtype="error_during_execution")
    reply = sub.SubscriptionAssistant._result_error(result)
    assert reply.error and expected in reply.text
