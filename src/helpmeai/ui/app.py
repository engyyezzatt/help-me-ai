"""The desktop window, built with NiceGUI.

Layout:

* Header: app name, "Rescan all" button.
* Left drawer: the folders being watched, with "Add folder" and remove buttons.
* Main area: one card per project with its type, Git state and file activity.

Slow work (scanning folders, calling git) runs in a background thread with
``run.io_bound`` so the window stays responsive.
"""

from __future__ import annotations

from datetime import datetime, timezone

from nicegui import app, run, ui

from ..config import database_path
from ..db import Database, ProjectRow
from ..service import WorkspaceService

service = WorkspaceService(Database(database_path()))

KIND_ICONS = {
    "Python": "code", "Node.js": "javascript", ".NET": "terminal",
    "Git": "commit", "Folder": "folder",
}


def time_ago(iso: str | None) -> str:
    """Turn an ISO timestamp into friendly text like '3 hours ago'."""
    if not iso:
        return "unknown"
    try:
        then = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    seconds = int((datetime.now(timezone.utc) - then).total_seconds())
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= size:
            n = seconds // size
            return f"{n} {unit}{'s' if n != 1 else ''} ago"
    return "just now"


def project_card(p: ProjectRow) -> None:
    with ui.card().classes("w-full"):
        with ui.row().classes("items-center w-full no-wrap"):
            ui.icon(KIND_ICONS.get(p.kinds[0], "folder_open"), size="md").classes("text-primary")
            with ui.column().classes("gap-0 grow"):
                ui.label(p.name).classes("text-lg font-medium")
                ui.label(p.path).classes("text-xs text-grey-7 break-all")
            for kind in p.kinds:
                ui.badge(kind, color="blue-grey-2", text_color="blue-grey-10")
        ui.separator()
        with ui.row().classes("gap-6 text-sm"):
            with ui.column().classes("gap-1"):
                ui.label("Files").classes("text-xs text-grey-7")
                ui.label(f"{p.file_count:,}")
            with ui.column().classes("gap-1"):
                ui.label("Last change").classes("text-xs text-grey-7")
                ui.label(time_ago(p.last_modified))
            if p.is_git:
                with ui.column().classes("gap-1"):
                    ui.label("Branch").classes("text-xs text-grey-7")
                    ui.label(p.git_branch or "unknown")
                with ui.column().classes("gap-1"):
                    ui.label("Uncommitted").classes("text-xs text-grey-7")
                    changed = p.git_changed_files or 0
                    ui.label(f"{changed} file{'s' if changed != 1 else ''}").classes(
                        "text-orange-8" if changed else "text-green-8")
        if p.is_git and p.git_last_commit_msg:
            ui.label(
                f"Last commit {time_ago(p.git_last_commit_at)}: {p.git_last_commit_msg}"
            ).classes("text-sm text-grey-8 italic")


@ui.refreshable
def folders_list() -> None:
    folders = service.folders()
    if not folders:
        ui.label("No folders yet. Add one to get started.").classes("text-sm text-grey-7")
    for f in folders:
        with ui.row().classes("items-center w-full no-wrap"):
            ui.icon("folder").classes("text-amber-8")
            ui.label(f.path).classes("text-sm grow break-all")
            ui.button(icon="close", on_click=lambda f=f: remove_folder(f.id)) \
                .props("flat dense round size=sm").tooltip("Stop watching (files are not touched)")


@ui.refreshable
def projects_view() -> None:
    projects = service.projects()
    if not projects:
        with ui.column().classes("items-center w-full mt-16 text-grey-7"):
            ui.icon("travel_explore", size="xl")
            ui.label("Add a folder on the left and your projects will show up here.")
        return
    git_count = sum(p.is_git for p in projects)
    ui.label(
        f"{len(projects)} project{'s' if len(projects) != 1 else ''}, {git_count} with Git"
    ).classes("text-sm text-grey-7")
    with ui.grid().classes("w-full gap-4 grid-cols-1 lg:grid-cols-2"):
        for p in projects:
            project_card(p)


def refresh_all() -> None:
    folders_list.refresh()
    projects_view.refresh()


async def add_folder_path(path: str) -> None:
    if not path:
        return
    notice = ui.notification(f"Scanning {path}...", spinner=True, timeout=None)
    try:
        await run.io_bound(service.add_folder, path)
        ui.notify("Folder added", type="positive")
    except ValueError as err:
        ui.notify(str(err), type="negative")
    finally:
        notice.dismiss()
    refresh_all()


async def pick_folder() -> None:
    """Open the system folder picker, or ask for a path when not in a native window."""
    native_window = getattr(app.native, "main_window", None)
    if native_window is not None:
        import webview  # only needed in native mode
        chosen = await native_window.create_file_dialog(dialog_type=webview.FileDialog.FOLDER)
        if chosen:
            await add_folder_path(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)
        return
    with ui.dialog() as dialog, ui.card().classes("w-96"):
        ui.label("Folder to watch").classes("text-lg")
        path_input = ui.input(placeholder=r"C:\Users\you\Projects").classes("w-full")
        with ui.row().classes("justify-end w-full"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Add", on_click=lambda: dialog.submit(path_input.value.strip()))
    await add_folder_path(await dialog)


def remove_folder(folder_id: int) -> None:
    service.remove_folder(folder_id)
    refresh_all()


async def rescan_all() -> None:
    notice = ui.notification("Rescanning all folders...", spinner=True, timeout=None)
    await run.io_bound(service.rescan_all)
    notice.dismiss()
    refresh_all()
    ui.notify("Up to date", type="positive")


@ui.page("/")
def index() -> None:
    ui.colors(primary="#5b5bd6")
    with ui.header().classes("items-center bg-white text-black shadow-sm"):
        ui.icon("auto_awesome", size="md").classes("text-primary")
        ui.label("Help Me AI").classes("text-xl font-semibold")
        ui.space()
        ui.button("Rescan all", icon="refresh", on_click=rescan_all).props("flat")
    with ui.left_drawer(value=True, bordered=True).classes("bg-grey-1").props("width=320"):
        ui.label("Watched folders").classes("text-base font-medium")
        ui.button("Add folder", icon="create_new_folder", on_click=pick_folder) \
            .classes("w-full my-2")
        folders_list()
        ui.separator().classes("my-4")
        with ui.row().classes("items-center text-xs text-grey-7 no-wrap"):
            ui.icon("lock", size="xs")
            ui.label("Read-only: this app never changes your files.")
    with ui.column().classes("w-full p-4 gap-4"):
        ui.label("Projects").classes("text-2xl font-semibold")
        projects_view()


def run_app(native: bool = True) -> None:
    ui.run(
        title="Help Me AI",
        native=native,
        window_size=(1200, 800) if native else None,
        reload=False,
        show_welcome_message=False,
    )
