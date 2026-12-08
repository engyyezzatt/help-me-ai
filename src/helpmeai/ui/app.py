"""The desktop window, built with NiceGUI.

Pages:

* ``/`` Dashboard: summary tiles, project cards, and a live activity feed.
* ``/project/{id}``: one project's file tree, uncommitted Git changes and
  recent activity.

Every page has a 2-second timer that asks the service for changed projects
and redraws when ``service.version`` moves. Slow work (scanning, git) runs in
a worker thread with ``run.io_bound`` so the window stays responsive.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from nicegui import app, run, ui

from ..config import database_path
from ..db import Database, FileEvent, ProjectRow
from ..filetree import build_tree
from ..git_info import status_label
from ..service import WorkspaceService

service = WorkspaceService(Database(database_path()))
app.on_startup(service.start_watching)
app.on_shutdown(service.stop_watching)

REFRESH_SECONDS = 2.0

KIND_ICONS = {
    "Python": "code", "Node.js": "javascript", ".NET": "terminal",
    "Git": "commit", "Folder": "folder",
}
EVENT_STYLE = {  # icon, colour
    "created": ("add_circle", "text-green-7"),
    "modified": ("edit", "text-blue-7"),
    "deleted": ("remove_circle", "text-red-7"),
    "moved": ("drive_file_move", "text-purple-7"),
}


# ---- helpers -------------------------------------------------------------------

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


def plural(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def live_refresh(*views) -> None:
    """Add a timer that refreshes ``views`` whenever something changed."""
    seen = {"version": service.version}

    async def tick() -> None:
        await run.io_bound(service.refresh_dirty_projects)
        if service.version != seen["version"]:
            seen["version"] = service.version
            for view in views:
                view.refresh()

    ui.timer(REFRESH_SECONDS, tick)


def page_header(back: bool = False) -> None:
    ui.colors(primary="#5b5bd6")
    with ui.header().classes("items-center bg-white text-black shadow-sm"):
        if back:
            ui.button(icon="arrow_back", on_click=lambda: ui.navigate.to("/")) \
                .props("flat round").tooltip("Back to dashboard")
        ui.icon("auto_awesome", size="md").classes("text-primary")
        ui.label("Help Me AI").classes("text-xl font-semibold")
        ui.space()
        ui.button("Rescan all", icon="refresh", on_click=rescan_all).props("flat")


def activity_row(e: FileEvent, show_project: bool = True) -> None:
    icon, colour = EVENT_STYLE.get(e.event, ("help", "text-grey-7"))
    with ui.row().classes("items-start w-full no-wrap gap-2 py-1"):
        ui.icon(icon, size="xs").classes(f"{colour} mt-1")
        with ui.column().classes("gap-0 grow min-w-0"):
            ui.label(e.rel_path).classes("text-sm break-all")
            meta = f"{e.event} · {time_ago(e.at)}"
            if show_project:
                meta = f"{e.project_name or 'outside a project'} · {meta}"
            ui.label(meta).classes("text-xs text-grey-7")


# ---- dashboard -------------------------------------------------------------------

def stat_tile(label: str, value: str, icon: str) -> None:
    with ui.card().classes("min-w-40 grow"):
        with ui.row().classes("items-center no-wrap gap-3"):
            ui.icon(icon, size="md").classes("text-primary")
            with ui.column().classes("gap-0"):
                ui.label(value).classes("text-2xl font-semibold")
                ui.label(label).classes("text-xs text-grey-7")


@ui.refreshable
def stats_view() -> None:
    s = service.stats()
    with ui.row().classes("w-full gap-4"):
        stat_tile("Projects", str(s.projects), "folder_special")
        stat_tile("Git repositories", str(s.git_repos), "commit")
        stat_tile("File changes today", str(s.changes_today), "bolt")
        stat_tile("Uncommitted files", str(s.uncommitted_files), "pending_actions")
    with ui.row().classes("items-center gap-4 text-xs text-grey-7"):
        with ui.row().classes("items-center gap-1"):
            ui.icon("circle", size="10px").classes("text-green-6" if s.watching else "text-grey-5")
            ui.label("Watching for changes" if s.watching else "Not watching")
        with ui.row().classes("items-center gap-1"):
            ui.icon("manage_search", size="xs")
            ui.label("Search index: not built yet (coming in Step 3)")


def project_card(p: ProjectRow) -> None:
    with ui.card().classes("w-full cursor-pointer hover:shadow-lg") \
            .on("click", lambda p=p: ui.navigate.to(f"/project/{p.id}")):
        with ui.row().classes("items-center w-full no-wrap"):
            ui.icon(KIND_ICONS.get(p.kinds[0], "folder_open"), size="md").classes("text-primary")
            with ui.column().classes("gap-0 grow min-w-0"):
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
                    ui.label(plural(changed, "file")).classes(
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
    with ui.grid().classes("w-full gap-4 grid-cols-1 xl:grid-cols-2"):
        for p in projects:
            project_card(p)


@ui.refreshable
def activity_view() -> None:
    events = service.recent_activity(40)
    if not events:
        ui.label("No changes yet. Edit a file in a watched folder and it shows up here.") \
            .classes("text-sm text-grey-7")
        return
    for e in events:
        activity_row(e)


def refresh_all() -> None:
    for view in (folders_list, projects_view, stats_view, activity_view):
        view.refresh()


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
    ui.notify("Up to date", type="positive")


@ui.page("/")
def index() -> None:
    page_header()
    with ui.left_drawer(value=True, bordered=True).classes("bg-grey-1").props("width=300"):
        ui.label("Watched folders").classes("text-base font-medium")
        ui.button("Add folder", icon="create_new_folder", on_click=pick_folder) \
            .classes("w-full my-2")
        folders_list()
        ui.separator().classes("my-4")
        with ui.row().classes("items-center text-xs text-grey-7 no-wrap"):
            ui.icon("lock", size="xs")
            ui.label("Read-only: this app never changes your files.")
    with ui.column().classes("w-full p-4 gap-4"):
        ui.label("Dashboard").classes("text-2xl font-semibold")
        stats_view()
        with ui.row().classes("w-full gap-4 no-wrap items-start"):
            with ui.column().classes("grow gap-2 min-w-0"):
                ui.label("Projects").classes("text-lg font-medium")
                projects_view()
            with ui.card().classes("w-96 shrink-0"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon("history").classes("text-primary")
                    ui.label("Recent activity").classes("text-lg font-medium")
                with ui.scroll_area().classes("h-[560px] w-full"):
                    activity_view()
    live_refresh(stats_view, projects_view, activity_view)


# ---- project detail ----------------------------------------------------------------

@ui.page("/project/{project_id}")
def project_page(project_id: int) -> None:
    page_header(back=True)
    p = service.project(project_id)
    if p is None:
        ui.label("This project is no longer being watched.").classes("p-8 text-grey-7")
        return

    @ui.refreshable
    def summary() -> None:
        fresh = service.project(project_id) or p
        with ui.row().classes("w-full gap-4"):
            stat_tile("Files", f"{fresh.file_count:,}", "description")
            stat_tile("Last change", time_ago(fresh.last_modified), "schedule")
            if fresh.is_git:
                stat_tile("Branch", fresh.git_branch or "unknown", "commit")
                stat_tile("Uncommitted", str(fresh.git_changed_files or 0), "pending_actions")

    @ui.refreshable
    def changes() -> None:
        files = service.git_changes(project_id)
        if not files:
            ui.label("Working tree clean: nothing uncommitted.").classes("text-sm text-green-8")
        for f in files:
            with ui.row().classes("items-center gap-2 no-wrap"):
                ui.badge(status_label(f.status), color="orange-2", text_color="orange-10") \
                    .classes("w-20 justify-center")
                ui.label(f.path).classes("text-sm break-all")

    @ui.refreshable
    def activity() -> None:
        events = service.recent_activity(100, project_id)
        if not events:
            ui.label("No changes recorded yet.").classes("text-sm text-grey-7")
        for e in events:
            activity_row(e, show_project=False)

    with ui.column().classes("w-full p-4 gap-4"):
        with ui.row().classes("items-center gap-3"):
            ui.icon(KIND_ICONS.get(p.kinds[0], "folder_open"), size="lg").classes("text-primary")
            with ui.column().classes("gap-0"):
                ui.label(p.name).classes("text-2xl font-semibold")
                ui.label(p.path).classes("text-xs text-grey-7")
        summary()
        with ui.tabs().classes("w-full").props("align=left") as tabs:
            files_tab = ui.tab("Files", icon="account_tree")
            changes_tab = ui.tab("Uncommitted changes", icon="difference")
            activity_tab = ui.tab("Activity", icon="history")
        with ui.tab_panels(tabs, value=files_tab).classes("w-full"):
            with ui.tab_panel(files_tab):
                nodes, truncated = build_tree(Path(p.path))
                if truncated:
                    ui.label("Large project: showing the first 3,000 items.") \
                        .classes("text-xs text-orange-8")
                ui.tree(nodes, label_key="label").props("dense").classes("w-full")
            with ui.tab_panel(changes_tab):
                if p.is_git:
                    changes()
                else:
                    ui.label("This project isn't a Git repository.").classes("text-sm text-grey-7")
            with ui.tab_panel(activity_tab):
                activity()
    live_refresh(summary, changes, activity)


def run_app(native: bool = True) -> None:
    ui.run(
        title="Help Me AI",
        native=native,
        window_size=(1280, 820) if native else None,
        reload=False,
        show_welcome_message=False,
    )
