"""UI pieces for tasks: cards, the edit dialog, the board and Claude suggestions.

Used by the Tasks page and by the Tasks tab on each project page. All logic
(storage, prompts, suggestions) lives in ``service.py`` and ``tasks.py``;
this module only draws things and calls the service.
"""

from __future__ import annotations

from typing import Callable

from nicegui import run, ui

from ..assistant.usage import short_tokens
from ..service import WorkspaceService
from ..tasks import KINDS, PRIORITIES, Task

PRIORITY_COLOURS = {"high": "red-2", "medium": "amber-2", "low": "grey-3"}
PRIORITY_TEXT = {"high": "red-10", "medium": "amber-10", "low": "grey-9"}
KIND_ICONS = {"task": "task_alt", "improvement": "auto_fix_high", "bug": "bug_report",
              "follow-up": "follow_the_signs"}
COLUMNS = (("todo", "To do", "radio_button_unchecked"),
           ("doing", "In progress", "pending"),
           ("done", "Done", "check_circle"))
NEXT_STATUS = {"todo": "doing", "doing": "done"}
PREV_STATUS = {"doing": "todo", "done": "doing"}


def show_prompt(service: WorkspaceService, task: Task) -> None:
    """Show the Claude Code prompt for a task, with a Copy button."""
    prompt = service.task_prompt(task.id)
    with ui.dialog() as dialog, ui.card().classes("w-[640px] max-w-full"):
        with ui.row().classes("items-center gap-2"):
            ui.icon("terminal").classes("text-primary")
            ui.label("Prompt for Claude Code").classes("text-lg font-medium")
        ui.label("Paste this into Claude Code in the project folder.").classes("text-xs text-grey-7")
        ui.textarea(value=prompt).props("readonly outlined autogrow").classes("w-full font-mono text-sm")

        def copy() -> None:
            ui.clipboard.write(prompt)
            ui.notify("Copied. Paste it into Claude Code.", type="positive")

        with ui.row().classes("justify-end w-full"):
            ui.button("Close", on_click=dialog.close).props("flat")
            ui.button("Copy", icon="content_copy", on_click=copy)
    dialog.open()


def edit_dialog(service: WorkspaceService, task: Task | None, on_saved: Callable[[], None],
                project_id: int | None = None) -> None:
    """Create a new task (task=None) or edit an existing one."""
    projects = {p.id: p.name for p in service.projects()}
    with ui.dialog() as dialog, ui.card().classes("w-[560px] max-w-full"):
        ui.label("Edit task" if task else "New task").classes("text-lg font-medium")
        title = ui.input("Title", value=task.title if task else "").classes("w-full")
        details = ui.textarea("Details", value=task.details if task else "") \
            .props("autogrow").classes("w-full")
        with ui.row().classes("w-full gap-4 no-wrap"):
            project = ui.select({0: "(no project)", **projects}, label="Project",
                                value=(task.project_id if task else project_id) or 0).classes("grow")
            kind = ui.select(list(KINDS), label="Type", value=task.kind if task else "task").classes("w-36")
            priority = ui.select(list(PRIORITIES), label="Priority",
                                 value=task.priority if task else "medium").classes("w-32")

        def save() -> None:
            fields = dict(title=title.value, details=details.value, kind=kind.value,
                          priority=priority.value, project_id=project.value or None)
            try:
                if task:
                    service.update_task(task.id, **fields)
                else:
                    service.add_task(fields.pop("title"), **fields)
            except ValueError as err:
                ui.notify(str(err), type="negative")
                return
            dialog.close()
            on_saved()

        with ui.row().classes("justify-end w-full"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Save", on_click=save)
    dialog.open()


def task_card(service: WorkspaceService, t: Task, refresh: Callable[[], None],
              show_project: bool = True) -> None:
    def set_status(status: str) -> None:
        service.update_task(t.id, status=status)
        refresh()

    def delete() -> None:
        service.delete_task(t.id)
        refresh()

    with ui.card().classes("w-full p-3 gap-1"):
        with ui.row().classes("items-start w-full no-wrap gap-2"):
            ui.icon(KIND_ICONS.get(t.kind, "task_alt")).classes("text-primary mt-1")
            with ui.column().classes("gap-0 grow min-w-0"):
                ui.label(t.title).classes("font-medium" + (" line-through text-grey-6" if t.status == "done" else ""))
                meta = [t.kind]
                if show_project and t.project_name:
                    meta.insert(0, t.project_name)
                if t.source == "claude":
                    meta.append("suggested by Claude")
                ui.label(" · ".join(meta)).classes("text-xs text-grey-7")
            ui.badge(t.priority, color=PRIORITY_COLOURS[t.priority], text_color=PRIORITY_TEXT[t.priority])
            with ui.button(icon="more_vert").props("flat dense round size=sm"):
                with ui.menu():
                    ui.menu_item("Copy as Claude Code prompt", on_click=lambda: show_prompt(service, t))
                    ui.menu_item("Edit", on_click=lambda: edit_dialog(service, t, refresh))
                    if t.status != "dismissed":
                        ui.menu_item("Dismiss", on_click=lambda: set_status("dismissed"))
                    ui.menu_item("Delete", on_click=delete)
        if t.details:
            ui.markdown(t.details).classes("text-sm text-grey-8")
        if t.files:
            with ui.expansion(f"{len(t.files)} related file{'s' if len(t.files) != 1 else ''}") \
                    .classes("text-xs w-full").props("dense"):
                for f in t.files:
                    ui.label(f).classes("text-xs break-all")
        with ui.row().classes("gap-1"):
            if t.status == "suggested":
                ui.button("Approve", icon="check", on_click=lambda: set_status("todo")) \
                    .props("dense unelevated size=sm")
                ui.button("Dismiss", icon="close", on_click=lambda: set_status("dismissed")) \
                    .props("dense flat size=sm")
            else:
                if t.status in PREV_STATUS:
                    ui.button(icon="arrow_back", on_click=lambda: set_status(PREV_STATUS[t.status])) \
                        .props("dense flat round size=sm").tooltip("Move back")
                if t.status in NEXT_STATUS:
                    label = "Start" if t.status == "todo" else "Mark done"
                    ui.button(label, icon="arrow_forward",
                              on_click=lambda: set_status(NEXT_STATUS[t.status])) \
                        .props("dense flat size=sm")
                ui.button("Claude Code prompt", icon="terminal", on_click=lambda: show_prompt(service, t)) \
                    .props("dense flat size=sm")


def suggestions(service: WorkspaceService, project_id: int | None, refresh: Callable[[], None]) -> None:
    items = service.task_list(project_id, ("suggested",))
    if not items:
        return
    with ui.card().classes("w-full bg-indigo-50"):
        with ui.row().classes("items-center gap-2"):
            ui.icon("auto_awesome").classes("text-primary")
            ui.label(f"Suggestions waiting for your review ({len(items)})").classes("font-medium")
            ui.space()

            def approve_all() -> None:
                for t in items:
                    service.update_task(t.id, status="todo")
                refresh()

            ui.button("Approve all", on_click=approve_all).props("flat dense size=sm")
        with ui.grid().classes("w-full gap-3 grid-cols-1 lg:grid-cols-2"):
            for t in items:
                task_card(service, t, refresh, show_project=project_id is None)


def board(service: WorkspaceService, project_id: int | None, refresh: Callable[[], None]) -> None:
    with ui.row().classes("w-full gap-4 no-wrap items-start"):
        for status, label, icon in COLUMNS:
            items = service.task_list(project_id, (status,))
            with ui.column().classes("grow basis-0 min-w-0 gap-2"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon(icon).classes("text-primary")
                    ui.label(f"{label} ({len(items)})").classes("font-medium")
                if not items:
                    ui.label("Nothing here.").classes("text-xs text-grey-6")
                for t in items[:100]:
                    task_card(service, t, refresh, show_project=project_id is None)


async def suggest_with_claude(service: WorkspaceService, project_id: int,
                              refresh: Callable[[], None]) -> None:
    project = service.project(project_id)
    name = project.name if project else "project"
    steps: list[str] = []
    notice = ui.notification(f"Claude is reviewing {name}...", spinner=True, timeout=None)

    def tick() -> None:
        if steps:
            notice.message = f"Claude is reviewing {name}: {steps[-1]}"

    timer = ui.timer(0.5, tick)
    try:
        reply, new = await run.io_bound(service.suggest_tasks, project_id, steps.append)
    finally:
        timer.cancel()
        notice.dismiss()
    if reply.error:
        ui.notify(reply.text, type="negative", multi_line=True, timeout=10000)
    else:
        used = f" ({short_tokens(reply.usage.total_tokens)} tokens)" if reply.usage else ""
        ui.notify(f"Claude suggested {len(new)} task{'s' if len(new) != 1 else ''} for {name}{used}. "
                  "Review them below.", type="positive")
    refresh()
