"""Sign-in helper: only two fixed Claude Code commands, parsed safely."""

import json
from types import SimpleNamespace

import pytest

from helpmeai.assistant import claude_login as cl


def test_only_allowed_commands(monkeypatch):
    monkeypatch.setattr(cl, "bundled_cli_path", lambda: "/x/claude")
    assert cl._command("auth", "status", "--json") == ["/x/claude", "auth", "status", "--json"]
    for bad in (("auth", "logout"), ("-p", "hi"), ("auth", "login")):
        with pytest.raises(PermissionError):
            cl._command(*bad)


def test_parse_status():
    s = cl.parse_status(json.dumps({"loggedIn": True, "subscriptionType": "max", "email": "a@b.c"}))
    assert s.signed_in and s.detail == "Claude Max" and s.email == "a@b.c"
    assert not cl.parse_status(json.dumps({"loggedIn": False})).signed_in
    assert not cl.parse_status("not json").signed_in


def test_sign_in_status_runs_status_only(monkeypatch):
    seen = {}
    monkeypatch.setattr(cl, "bundled_cli_path", lambda: "/x/claude")

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        return SimpleNamespace(stdout='{"loggedIn": true}')

    monkeypatch.setattr(cl.subprocess, "run", fake_run)
    assert cl.sign_in_status().signed_in
    assert seen["cmd"][1:] == ["auth", "status", "--json"]


def test_missing_cli_is_reported(monkeypatch):
    monkeypatch.setattr(cl, "bundled_cli_path", lambda: None)
    status = cl.sign_in_status()
    assert not status.signed_in and not status.available
