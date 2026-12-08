"""Answer questions with your Claude subscription, through Claude Code.

This is the default way the app talks to Claude. Instead of an API key, it
runs Claude Code (bundled with the ``claude-agent-sdk`` package) in the
background, signed in with your own Claude account. Usage counts against
your Claude plan, the same as using Claude Code yourself.

Sign in once with ``Sign in to Claude.bat`` (or ``python -m helpmeai --login``).

Locked down so it stays read-only:

* ``tools=[]`` turns off **every** built-in Claude Code tool (no Bash, Write,
  Edit, Read, web access, ...). The built-ins are also listed in
  ``disallowed_tools`` as a second lock.
* The only tools Claude gets are this app's own (``assistant/tools.py``),
  served in-process over MCP: list projects, search, list folder, read file,
  list tasks and propose task. They go through ``WorkspaceTools.check_path``.
* ``permission_mode="dontAsk"`` denies anything not pre-approved, so nothing
  can stop and wait for a permission prompt.
* ``setting_sources=[]`` ignores your personal and project Claude Code
  settings, hooks and plugins, so they can't add tools here.
* It runs from the app data folder, never inside a project.

Personal use only: Anthropic doesn't allow apps that are given to other people
to use claude.ai sign-in. If you ever share this app, switch it to API keys.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from ..config import Settings, app_data_dir
from .chat import SYSTEM_PROMPT, Reply, Source, describe_step
from .tools import TOOL_DEFINITIONS, ToolError, WorkspaceTools
from .usage import plan_limit_from_event, usage_from_claude_code

log = logging.getLogger(__name__)

SERVER_NAME = "helpmeai"
MAX_TURNS = 30
# Built-in Claude Code tools, blocked by name as a second lock behind tools=[].
BLOCKED_BUILTINS = [
    "Bash", "BashOutput", "KillShell", "Write", "Edit", "MultiEdit", "NotebookEdit",
    "Read", "Glob", "Grep", "LS", "WebFetch", "WebSearch", "Task", "Agent", "TodoWrite",
    "Skill", "SlashCommand", "ExitPlanMode", "Monitor", "CronCreate",
]
NOT_SIGNED_IN = (
    "Claude isn't signed in yet. Click **Sign in to Claude** in the sidebar (or double-click "
    "**Sign in to Claude.bat** in the Help Me AI folder), sign in with your Claude account, "
    "then ask again. You only need to do this once."
)


AUTH_HINTS = ("login", "logged in", "signed in", "sign in", "authentication", "unauthorized")


def looks_like_auth_error(text: str, status: int | None = None) -> bool:
    return status == 401 or any(h in text.lower() for h in AUTH_HINTS)


def tool_names() -> list[str]:
    return [f"mcp__{SERVER_NAME}__{t['name']}" for t in TOOL_DEFINITIONS]


def build_tools(tools: WorkspaceTools, on_call: Callable[[str, dict], None]) -> list:
    """Wrap each of the app's tools as an SDK MCP tool."""
    from claude_agent_sdk import tool

    def make(defn: dict[str, Any]):
        name = defn["name"]

        @tool(name, defn["description"], defn["input_schema"])
        async def handler(args: dict[str, Any]) -> dict[str, Any]:
            on_call(name, args)
            try:
                text = await asyncio.to_thread(tools.run, name, dict(args))
                return {"content": [{"type": "text", "text": text}]}
            except (ToolError, TypeError, OSError) as exc:
                return {"content": [{"type": "text", "text": str(exc)}], "is_error": True}

        return handler

    return [make(d) for d in TOOL_DEFINITIONS]


def build_server(tools: WorkspaceTools, on_call: Callable[[str, dict], None]):
    """Serve the app's read-only tools in-process over MCP."""
    from claude_agent_sdk import create_sdk_mcp_server

    return create_sdk_mcp_server(name=SERVER_NAME, version="1.0.0",
                                 tools=build_tools(tools, on_call))


def build_options(settings: Settings, server, resume: str | None,
                  system_prompt: str = SYSTEM_PROMPT):
    from claude_agent_sdk import ClaudeAgentOptions

    return ClaudeAgentOptions(
        tools=[],                              # no built-in tools at all
        disallowed_tools=BLOCKED_BUILTINS,
        mcp_servers={SERVER_NAME: server},
        allowed_tools=tool_names(),
        permission_mode="dontAsk",
        setting_sources=[],
        system_prompt=system_prompt,
        model=settings.model,
        effort=settings.effort,
        max_turns=MAX_TURNS,
        cwd=str(app_data_dir()),
        resume=resume,
    )


class SubscriptionAssistant:
    """Same interface as ``chat.Assistant``, but uses Claude Code sign-in."""

    def __init__(self, tools: WorkspaceTools, settings: Settings,
                 system_prompt: str = SYSTEM_PROMPT):
        self.tools = tools
        self.settings = settings
        self.system_prompt = system_prompt
        self.session_id: str | None = None

    @property
    def messages(self) -> list:
        """Truthy once a conversation has started (the UI checks this)."""
        return [self.session_id] if self.session_id else []

    def reset(self) -> None:
        self.session_id = None

    def ask(self, question: str, on_step: Callable[[str], None] | None = None) -> Reply:
        try:
            return asyncio.run(self._ask(question, on_step))
        except Exception as exc:  # keep the UI alive whatever happens
            return self._error_reply(exc)

    async def _ask(self, question: str, on_step) -> Reply:
        from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock, query
        try:
            from claude_agent_sdk import RateLimitEvent
        except ImportError:  # older SDKs
            RateLimitEvent = ()

        reply = Reply(text="")
        seen: set[str] = set()

        def on_call(name: str, args: dict) -> None:
            step = describe_step(name, args)
            reply.steps.append(step)
            if on_step:
                on_step(step)
            if name == "read_file" and args.get("path") and args["path"] not in seen:
                seen.add(args["path"])
                reply.sources.append(Source(args["path"], args["path"]))

        server = build_server(self.tools, on_call)
        options = build_options(self.settings, server, self.session_id, self.system_prompt)
        texts: list[str] = []
        call_usages: dict[str, dict] = {}  # one entry per model call (by message id)
        result = None
        plan = None
        async for message in query(prompt=question, options=options):
            if isinstance(message, AssistantMessage):
                texts.extend(b.text for b in message.content if isinstance(b, TextBlock))
                if message.usage and message.parent_tool_use_id is None:
                    # Claude Code sends one message per content block, with the
                    # same id and usage, so keep one entry per model call.
                    call_usages[message.message_id or str(len(call_usages))] = message.usage
            elif RateLimitEvent and isinstance(message, RateLimitEvent):
                plan = plan_limit_from_event(message.rate_limit_info)
            elif isinstance(message, ResultMessage):
                result = message

        if result is None:
            reply.text, reply.error = "Claude didn't return an answer.", True
            reply.plan = plan
            return reply
        if result.is_error:
            failed = self._result_error(result)
            failed.plan = plan
            return failed
        reply.usage = usage_from_claude_code(list(call_usages.values()), result)
        reply.plan = plan
        self.session_id = result.session_id
        reply.text = (result.result or (texts[-1] if texts else "")).strip() or "(No answer.)"
        return reply

    @staticmethod
    def _result_error(result) -> Reply:
        detail = " ".join(filter(None, [result.result, *(result.errors or [])]))
        if looks_like_auth_error(detail, result.api_error_status):
            return Reply(text=NOT_SIGNED_IN, error=True)
        if result.subtype == "error_max_turns":
            return Reply(text="I looked at a lot of files but couldn't finish. Try a narrower question.",
                         error=True)
        if result.api_error_status == 429:
            return Reply(text="You've reached your Claude plan's usage limit for now. "
                              "Please try again later.", error=True)
        return Reply(text=f"Claude couldn't answer: {detail or result.subtype}", error=True)

    @staticmethod
    def _error_reply(exc: Exception) -> Reply:
        name = type(exc).__name__
        text = str(exc)
        if name == "CLINotFoundError":
            return Reply(text="Claude Code isn't installed. Run `pip install -e .` in the "
                              "Help Me AI folder (or the Start Help Me AI.bat setup) again.", error=True)
        if looks_like_auth_error(text, getattr(exc, "api_error_status", None)):
            return Reply(text=NOT_SIGNED_IN, error=True)
        if getattr(exc, "api_error_status", None) == 429:
            return Reply(text="You've reached your Claude plan's usage limit for now. "
                              "Please try again later.", error=True)
        log.exception("Subscription assistant failed")
        return Reply(text=f"Something went wrong talking to Claude ({name}): {text[:300]}", error=True)


def bundled_cli_path() -> str | None:
    """Path of the Claude Code binary that ships with claude-agent-sdk."""
    import platform
    from pathlib import Path

    import claude_agent_sdk

    name = "claude.exe" if platform.system() == "Windows" else "claude"
    path = Path(claude_agent_sdk.__file__).parent / "_bundled" / name
    return str(path) if path.is_file() else None
