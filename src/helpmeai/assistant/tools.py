"""The tools Claude may use. Every one of them is read-only.

Safety rules (also in ``docs/SAFETY.md``):

* There is no tool that writes, deletes, moves or runs anything.
* ``read_file`` and ``list_folder`` only accept paths inside a watched
  project. Paths are resolved first, so ``..`` tricks and links that point
  outside are refused.
* Reads are capped (``MAX_READ_LINES`` lines, ``MAX_READ_CHARS`` characters)
  so one call can't flood the conversation.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..db import Database
from ..indexer.index import SearchIndex
from ..indexer.parsers import extract_text
from ..scanner import is_ignored_dir

MAX_READ_LINES = 400
MAX_READ_CHARS = 40_000
MAX_LIST_ENTRIES = 300


class ToolError(Exception):
    """A problem to report back to Claude as an error result."""


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_projects",
        "description": (
            "List every project the user is watching, with its id, folder path, type, "
            "Git branch, uncommitted file count and last change time. Call this first "
            "when you need to know which projects exist."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "search_files",
        "description": (
            "Full-text search over the indexed contents of the user's project files "
            "(code, text, Markdown, PDF and Word documents). Returns the best matching "
            "passages with file paths and line ranges. Use specific words likely to appear "
            "in the files (function names, terms from a spec). Optionally limit to one project."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Words to search for."},
                "project_id": {
                    "type": "integer",
                    "description": "Only search this project (id from list_projects), or 0 for all projects.",
                },
            },
            "required": ["query", "project_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "list_folder",
        "description": (
            "List the files and sub-folders of a folder inside a watched project. "
            "Use an absolute path from list_projects or from earlier results."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Absolute folder path."}},
            "required": ["path"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "read_file",
        "description": (
            "Read a file inside a watched project, with line numbers. Works for code, text, "
            "PDF and Word files. Reads at most 400 lines per call; use start_line to page "
            "through longer files."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute file path."},
                "start_line": {"type": "integer", "description": "First line to read, from 1."},
            },
            "required": ["path", "start_line"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


class WorkspaceTools:
    """Runs Claude's tool calls against the user's watched projects."""

    def __init__(self, db: Database, index: SearchIndex):
        self.db = db
        self.index = index

    # ---- safety -------------------------------------------------------------

    def project_roots(self) -> list[Path]:
        return [Path(p.path).resolve() for p in self.db.list_projects()]

    def check_path(self, raw: str) -> Path:
        """Resolve ``raw`` and make sure it is inside a watched project."""
        if not raw:
            raise ToolError("A path is required.")
        path = Path(raw).expanduser().resolve()
        for root in self.project_roots():
            if path == root or path.is_relative_to(root):
                if any(is_ignored_dir(part) for part in path.relative_to(root).parts):
                    raise ToolError("That folder is excluded from the workspace.")
                return path
        raise ToolError("That path is outside the watched projects, so I can't access it.")

    # ---- tools --------------------------------------------------------------

    def run(self, name: str, args: dict[str, Any]) -> str:
        handler = getattr(self, f"tool_{name}", None)
        if handler is None:
            raise ToolError(f"Unknown tool: {name}")
        return handler(**args)

    def tool_list_projects(self) -> str:
        projects = [{
            "id": p.id, "name": p.name, "path": p.path, "kinds": p.kinds,
            "git_branch": p.git_branch, "uncommitted_files": p.git_changed_files,
            "files": p.file_count, "last_change": p.last_modified,
        } for p in self.db.list_projects()]
        return json.dumps(projects, indent=1)

    def tool_search_files(self, query: str, project_id: int = 0) -> str:
        hits = self.index.search(query, project_id=project_id or None, limit=8)
        if not hits:
            return "No matches. Try different or fewer words, or list_folder to browse."
        out = []
        for h in hits:
            out.append(
                f"## {h.project_name}: {h.rel_path} (lines {h.start_line}-{h.end_line})\n"
                f"path: {h.path}\n{h.text[:1500]}"
            )
        return "\n\n".join(out)

    def tool_list_folder(self, path: str) -> str:
        folder = self.check_path(path)
        if not folder.is_dir():
            raise ToolError("That is not a folder.")
        entries = []
        for entry in sorted(os.scandir(folder), key=lambda e: (not e.is_dir(), e.name.lower())):
            if entry.is_dir() and is_ignored_dir(entry.name):
                continue
            entries.append(entry.name + ("/" if entry.is_dir() else ""))
            if len(entries) >= MAX_LIST_ENTRIES:
                entries.append("... (more entries not shown)")
                break
        return "\n".join(entries) or "(empty folder)"

    def tool_read_file(self, path: str, start_line: int = 1) -> str:
        file = self.check_path(path)
        if not file.is_file():
            raise ToolError("That is not a file.")
        text = extract_text(file)
        if text is None:
            raise ToolError("I can't read this kind of file, or it is too large.")
        lines = text.splitlines()
        start = max(1, start_line)
        chosen = lines[start - 1:start - 1 + MAX_READ_LINES]
        body = "\n".join(f"{n:>5}  {line}" for n, line in enumerate(chosen, start=start))
        body = body[:MAX_READ_CHARS]
        end = start + len(chosen) - 1
        footer = f"\n[lines {start}-{end} of {len(lines)}]"
        return body + footer
