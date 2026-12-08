"""The conversation loop with the Claude API.

How a question is answered:

1. The question (plus the conversation so far) is sent to Claude together
   with the read-only tools from ``tools.py``.
2. When Claude asks to use a tool, we run it locally on this computer and
   send the result back. This repeats until Claude writes its answer, up to
   ``MAX_TOOL_ROUNDS`` rounds.
3. Every file Claude searched or read is collected as a *source*, so the UI
   can show where the answer came from.

Only the passages Claude asks for are sent to the API, not whole projects.
The model defaults to Claude Opus 5.5 and can be changed in Settings.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

import anthropic

from ..config import Settings
from .tools import TOOL_DEFINITIONS, ToolError, WorkspaceTools
from .usage import PlanLimit, Usage

log = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 15
MAX_TOKENS = 16000
# Models that support the server-side refusal fallback.
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-1", "claude-fable-5-2",
                   "claude-sonnet-5-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"

SYSTEM_PROMPT = """\
You are Help Me AI, a friendly assistant built into a desktop app that watches the \
user's software projects. You help them understand their projects, keep track of \
what changed, and plan next steps.

You can only read. You have tools to list the watched projects, search the indexed \
file contents, list folders and read files. You cannot change files or run anything; \
the user makes changes themselves with Claude Code. When they ask for a change, \
explain what should change and where, and offer a ready-to-use prompt for Claude Code.

You can also keep their to-do list: list_tasks shows it, and propose_task saves a \
suggestion that the user approves on the Tasks page. Use propose_task when they ask \
for to-dos, next steps or improvements, then tell them the suggestions are waiting \
for review.

Answer from the files, not from guesses: search or read before you state how \
something works. Mention the files you relied on, with line numbers where useful, \
like `src/app.py` (lines 10-40). If the files don't contain the answer, say so. \
Keep answers clear and concise, and use Markdown."""


@dataclass
class Source:
    path: str
    label: str  # what to show, e.g. "src/app.py (lines 1-60)"


@dataclass
class Reply:
    text: str
    sources: list[Source] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)  # e.g. 'Searched for "login"'
    error: bool = False
    usage: Usage | None = None      # tokens used for this question
    plan: PlanLimit | None = None  # plan limit, when the subscription reports it


def describe_step(name: str, args: dict[str, Any]) -> str:
    if name == "search_files":
        return f'Searched for "{args.get("query", "")}"'
    if name == "read_file":
        return f"Read {args.get('path', '')}"
    if name == "list_folder":
        return f"Listed {args.get('path', '')}"
    if name == "propose_task":
        return f"Suggested task: {args.get('title', '')}"
    if name == "list_tasks":
        return "Checked the task list"
    return "Listed projects"


class Assistant:
    """One conversation. Keeps its own history between questions."""

    def __init__(self, tools: WorkspaceTools, settings: Settings,
                 client: anthropic.Anthropic | None = None, system_prompt: str = SYSTEM_PROMPT):
        self.tools = tools
        self.settings = settings
        self.client = client or (
            anthropic.Anthropic(api_key=settings.api_key) if settings.api_key
            else anthropic.Anthropic()  # env var or `ant auth login`
        )
        self.messages: list[dict[str, Any]] = []
        self.system_prompt = system_prompt

    def reset(self) -> None:
        self.messages = []

    def _create(self):
        kwargs: dict[str, Any] = dict(
            model=self.settings.model,
            max_tokens=MAX_TOKENS,
            system=self.system_prompt,
            tools=TOOL_DEFINITIONS,
            messages=self.messages,
            output_config={"effort": self.settings.effort},
        )
        if self.settings.model in FALLBACK_MODELS:
            kwargs.update(betas=[FALLBACK_BETA], fallbacks="default")
        return self.client.beta.messages.create(**kwargs)

    def ask(self, question: str, on_step: Callable[[str], None] | None = None) -> Reply:
        """Answer one question. ``on_step`` is called as each tool runs."""
        checkpoint = len(self.messages)
        self.messages.append({"role": "user", "content": question})
        reply = Reply(text="", usage=Usage())
        seen_sources: set[str] = set()

        try:
            for _ in range(MAX_TOOL_ROUNDS):
                response = self._create()
                reply.usage.add_call(getattr(response, "usage", None))
                # Keep every block (including thinking) so the next request is valid.
                self.messages.append({"role": "assistant", "content": response.content})

                if response.stop_reason == "refusal":
                    reply.text = "Sorry, I can't help with that request."
                    reply.error = True
                    break

                text = "\n\n".join(b.text for b in response.content if b.type == "text").strip()
                tool_calls = [b for b in response.content if b.type == "tool_use"]

                if response.stop_reason != "tool_use" or not tool_calls:
                    reply.text = text or "(No answer was returned.)"
                    if response.stop_reason == "max_tokens":
                        reply.text += "\n\n_(The answer was cut off because it was too long.)_"
                    break

                results = []
                for call in tool_calls:
                    args = dict(call.input or {})
                    step = describe_step(call.name, args)
                    reply.steps.append(step)
                    if on_step:
                        on_step(step)
                    try:
                        output = self.tools.run(call.name, args)
                        results.append({"type": "tool_result", "tool_use_id": call.id,
                                        "content": output})
                        self._collect_sources(call.name, args, output, reply, seen_sources)
                    except (ToolError, TypeError, OSError) as exc:
                        results.append({"type": "tool_result", "tool_use_id": call.id,
                                        "content": str(exc), "is_error": True})
                self.messages.append({"role": "user", "content": results})
            else:
                reply.text = "I looked at a lot of files but couldn't finish. Try a narrower question."
                reply.error = True
        except anthropic.AuthenticationError:
            reply.text = ("Claude couldn't sign in. Add your Anthropic API key in Settings, "
                          "or run `ant auth login` in a terminal.")
            reply.error = True
        except anthropic.RateLimitError:
            reply.text = "Claude is busy right now (rate limit). Please try again in a minute."
            reply.error = True
        except anthropic.APIStatusError as exc:
            reply.text = f"Claude returned an error ({exc.status_code}): {exc.message}"
            reply.error = True
        except anthropic.APIConnectionError:
            reply.text = "I couldn't reach Claude. Check your internet connection."
            reply.error = True
        except anthropic.AnthropicError as exc:
            reply.text = f"Something went wrong talking to Claude: {exc}"
            reply.error = True
        except TypeError as exc:
            # The SDK raises TypeError when no API key or sign-in is configured.
            if "authentication" not in str(exc).lower():
                raise
            reply.text = ("Claude isn't set up yet. Add your Anthropic API key in Settings, "
                          "or run `ant auth login` in a terminal.")
            reply.error = True

        if reply.error:
            # Roll back so a failed turn doesn't leave a broken history behind.
            del self.messages[checkpoint:]
        return reply

    @staticmethod
    def _collect_sources(name: str, args: dict, output: str, reply: Reply, seen: set[str]) -> None:
        if name == "read_file":
            path = args.get("path", "")
            if path and path not in seen:
                seen.add(path)
                reply.sources.append(Source(path, path))
        elif name == "search_files":
            for line in output.splitlines():
                if line.startswith("path: "):
                    path = line[6:]
                    if path not in seen:
                        seen.add(path)
                        reply.sources.append(Source(path, path))


SUGGEST_PROMPT = """\
Review the project "{name}" (id {id}, folder {path}) and suggest what the user \
should do next.

What I know right now:
{context}

Look at the code and docs as much as you need (README, TODOs, recent changes, \
uncommitted files, requirements in docs or PDFs). Then call propose_task for each \
of the 3 to 6 most useful tasks: follow-ups on recent work, bugs or risks you \
found, missing tests or docs, and improvements. Don't repeat tasks already on the \
list. Finish with a two or three sentence summary of the project's state."""


def suggestion_request(project, recent: list[str], changes: list[str], tasks: list[str]) -> str:
    """Build the message that asks Claude to review one project."""
    context = [
        "Recent file activity:\n" + ("\n".join(recent) or "(none recorded)"),
        "Uncommitted Git changes:\n" + ("\n".join(changes) or "(none, or not a Git repo)"),
        "Current tasks:\n" + ("\n".join(tasks) or "(none yet)"),
    ]
    return SUGGEST_PROMPT.format(name=project.name, id=project.id, path=project.path,
                                 context="\n\n".join(context))
