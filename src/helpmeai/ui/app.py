"""The desktop window, built with NiceGUI.

Pages (all share the sidebar from ``ui/shell.py``):

* ``/`` Home: a greeting, a plain-language summary, quick actions, colourful
  tiles, project cards and a timeline of recent changes.
* ``/project/{id}``: one project's files, uncommitted Git changes, activity
  and tasks.
* ``/ask``: chat with Claude about your projects, with sources and a usage
  bar (tokens per question, context used, plan limit).
* ``/tasks``: to-dos, improvements and follow-ups; Claude's suggestions wait
  here for approval.

Every page has a 2-second timer that asks the service for changed projects
and redraws when ``service.version`` moves. Slow work (scanning, git, Claude)
runs in a worker thread with ``run.io_bound`` so the window stays responsive.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from nicegui import app, run, ui

from ..assistant.usage import Usage
from ..config import database_path
from ..db import Database, FileEvent, ProjectRow
from ..filetree import build_tree
from ..friendly import (EVENT_VERBS, avatar, day_group, greeting, plural, project_health,
                        split_path, summary_sentence, time_ago)
from ..git_info import status_label
from ..service import WorkspaceService
from . import tasks_view
from .shell import shell
from .usage_view import answer_footer, usage_bar

ASSETS = Path(__file__).resolve().parent.parent / "assets"
app.add_static_files("/assets", ASSETS)

service = WorkspaceService(Database(database_path()))
app.on_startup(service.start_watching)
app.on_shutdown(service.stop_watching)

REFRESH_SECONDS = 2.0

EVENT_STYLE = {  # icon, colour
    "created": ("add_circle", "text-green-6"),
    "modified": ("edit", "text-indigo-5"),
    "deleted": ("delete", "text-red-6"),
    "moved": ("drive_file_move", "text-purple-6"),
}
TILE_COLOURS = {  # icon background, icon colour
    "indigo": ("#e0e7ff", "#4f46e5"), "amber": ("#fef3c7", "#d97706"),
    "orange": ("#ffedd5", "#ea580c"), "teal": ("#ccfbf1", "#0d9488"),
    "green": ("#dcfce7", "#16a34a"),
}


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


def pill(text: str, tone: str, icon: str | None = None) -> None:
    with ui.element("span").classes(f"hm-pill hm-{tone}"):
        if icon:
            ui.icon(icon, size="14px")
        ui.label(text)


# ---- folders (sidebar) ---------------------------------------------------------

@ui.refreshable
def folders_list() -> None:
    folders = service.folders()
    if not folders:
        ui.label("No folders yet.").classes("text-xs hm-muted px-3")
    for f in folders:
        name = Path(f.path).name or f.path
        with ui.row().classes("hm-nav-item w-full no-wrap py-1").style("padding: 6px 8px 6px 12px"):
            ui.icon("folder", size="18px").classes("text-amber-7")
            ui.label(name).classes("grow text-sm truncate").tooltip(f.path)
            ui.button(icon="close", on_click=lambda f=f: remove_folder(f.id)) \
                .props("flat dense round size=xs").tooltip("Stop watching (your files are not touched)")


async def add_folder_path(path: str) -> None:
    if not path:
        return
    notice = ui.notification(f"Looking through {path}...", spinner=True, timeout=None)
    try:
        await run.io_bound(service.add_folder, path)
        ui.notify("Folder added. Your projects are on the Home page.", type="positive")
    except ValueError as err:
        ui.notify(str(err), type="negative")
    finally:
        notice.dismiss()
    refresh_home()


async def pick_folder() -> None:
    """Open the system folder picker, or ask for a path when not in a native window."""
    native_window = getattr(app.native, "main_window", None)
    if native_window is not None:
        import webview  # only needed in native mode
        chosen = await native_window.create_file_dialog(dialog_type=webview.FileDialog.FOLDER)
        if chosen:
            await add_folder_path(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)
        return
    with ui.dialog() as dialog, ui.card().classes("w-[440px] p-6"):
        ui.label("Which folder should I watch?").classes("text-lg font-semibold")
        ui.label("Pick the folder that holds your projects. I only read it.").classes("text-sm hm-muted")
        path_input = ui.input(placeholder=r"C:\Users\you\Projects").classes("w-full").props("outlined")
        with ui.row().classes("justify-end w-full"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Add folder", on_click=lambda: dialog.submit(path_input.value.strip())) \
                .props("unelevated")
    await add_folder_path(await dialog)


def remove_folder(folder_id: int) -> None:
    service.remove_folder(folder_id)
    refresh_home()


async def rescan_all() -> None:
    notice = ui.notification("Checking all folders...", spinner=True, timeout=None)
    await run.io_bound(service.rescan_all)
    notice.dismiss()
    ui.notify("Everything is up to date", type="positive")


def page(active: str) -> None:
    shell(service, active, folders_list, pick_folder)


# ---- home ----------------------------------------------------------------------

def stat_tile(label: str, value: str, icon: str, colour: str, hint: str = "") -> None:
    bg, fg = TILE_COLOURS[colour]
    with ui.card().classes("p-4 hm-hover"):
        with ui.row().classes("items-center no-wrap gap-3"):
            with ui.element("div").classes("hm-tile-icon").style(f"background:{bg}"):
                ui.icon(icon, size="22px").style(f"color:{fg}")
            with ui.column().classes("gap-0 min-w-0"):
                ui.label(value).classes("text-2xl font-bold leading-tight")
                ui.label(label).classes("text-xs hm-muted")
        if hint:
            ui.tooltip(hint)


@ui.refreshable
def hero_view() -> None:
    s = service.stats()
    with ui.card().classes("hm-hero w-full p-6"):
        with ui.row().classes("items-center w-full gap-4"):
            with ui.column().classes("gap-1 grow min-w-[280px]"):
                ui.label(f"{greeting()} 👋").classes("text-2xl font-bold")
                ui.label(summary_sentence(s.projects, s.changes_today, s.uncommitted_files,
                                          s.suggested_tasks)).classes("text-base hm-muted")
            with ui.row().classes("gap-2"):
                ui.button("Ask Claude", icon="forum", on_click=lambda: ui.navigate.to("/ask")) \
                    .props("unelevated color=white text-color=primary")
                if s.suggested_tasks:
                    ui.button("Review suggestions", icon="auto_awesome",
                              on_click=lambda: ui.navigate.to("/tasks")) \
                        .props("outline color=white")
                ui.button("Add folder", icon="create_new_folder", on_click=pick_folder) \
                    .props("outline color=white")


@ui.refreshable
def stats_view() -> None:
    s = service.stats()
    with ui.grid().classes("w-full gap-4 grid-cols-2 md:grid-cols-3 xl:grid-cols-5"):
        stat_tile("Projects", str(s.projects), "folder_special", "indigo",
                  f"{plural(s.git_repos, 'project')} use Git")
        stat_tile("Changed today", str(s.changes_today), "bolt", "amber")
        stat_tile("Not committed", str(s.uncommitted_files), "pending_actions", "orange",
                  "Files changed since your last Git commit")
        stat_tile("Searchable files", f"{s.indexed_files:,}", "manage_search", "teal",
                  "Files Claude can search when you ask a question")
        stat_tile("Open tasks", str(s.open_tasks), "checklist", "green",
                  f"{s.suggested_tasks} new suggestions" if s.suggested_tasks else "")
    with ui.row().classes("items-center gap-4 text-xs hm-muted"):
        with ui.row().classes("items-center gap-1"):
            ui.icon("circle", size="10px").classes("text-green-6" if s.watching else "text-grey-5")
            ui.label("Watching for changes" if s.watching else "Not watching")
        with ui.row().classes("items-center gap-1"):
            st = s.indexing
            if st.state == "indexing":
                ui.spinner(size="xs")
                progress = f" ({st.done:,} of {st.total:,} files)" if st.total else ""
                ui.label(f"Reading {st.project} so Claude can search it{progress}")
            else:
                ui.icon("check_circle", size="xs").classes("text-green-6")
                ui.label("Search is up to date")
            if s.index_errors:
                ui.label(f"· {plural(s.index_errors, 'file')} couldn't be read").classes("text-orange-8")
        ui.space()
        ui.button("Check again", icon="refresh", on_click=rescan_all).props("flat dense size=sm")


def project_card(p: ProjectRow) -> None:
    letter, bg, fg = avatar(p.name)
    health = project_health(p.is_git, p.git_changed_files)
    with ui.card().classes("w-full p-5 gap-3 cursor-pointer hm-hover") \
            .on("click", lambda p=p: ui.navigate.to(f"/project/{p.id}")):
        with ui.row().classes("items-center w-full no-wrap gap-3"):
            ui.label(letter).classes("hm-avatar").style(f"background:{bg};color:{fg}")
            with ui.column().classes("gap-0 grow min-w-0"):
                ui.label(p.name).classes("text-lg font-semibold truncate w-full")
                ui.label(", ".join(k for k in p.kinds if k != "Folder") or "Folder") \
                    .classes("text-xs hm-muted")
            ui.icon("chevron_right").classes("hm-muted")
        pill(health.text, health.tone, health.icon)
        with ui.row().classes("gap-4 text-sm hm-muted"):
            with ui.row().classes("items-center gap-1"):
                ui.icon("description", size="16px")
                ui.label(plural(p.file_count, "file"))
            with ui.row().classes("items-center gap-1"):
                ui.icon("schedule", size="16px")
                ui.label(f"changed {time_ago(p.last_modified)}")
            if p.is_git and p.git_branch:
                with ui.row().classes("items-center gap-1"):
                    ui.icon("call_split", size="16px")
                    ui.label(p.git_branch)
        if p.is_git and p.git_last_commit_msg:
            with ui.row().classes("items-start gap-2 no-wrap text-sm w-full"):
                ui.icon("commit", size="16px").classes("hm-muted mt-[2px]")
                ui.label(f"“{p.git_last_commit_msg}” · {time_ago(p.git_last_commit_at)}") \
                    .classes("italic truncate")


def onboarding() -> None:
    with ui.card().classes("w-full p-8 items-center gap-4"):
        ui.icon("waving_hand", size="48px").classes("text-amber-6")
        ui.label("Welcome! Let's set things up").classes("text-xl font-bold")
        ui.label("It takes three small steps.").classes("hm-muted")
        with ui.row().classes("gap-4 justify-center mt-2"):
            for n, icon, title, text in (
                    (1, "create_new_folder", "Add a folder", "Pick the folder where your projects live."),
                    (2, "visibility", "I keep watch", "I notice every change and keep a searchable index."),
                    (3, "forum", "Ask Claude", "Ask questions and get to-dos about your projects.")):
                with ui.card().classes("w-56 p-4 gap-2 items-center text-center shadow-none"):
                    ui.label(str(n)).classes("hm-avatar").style("background:#e0e7ff;color:#4f46e5")
                    ui.icon(icon, size="28px").classes("text-primary")
                    ui.label(title).classes("font-semibold")
                    ui.label(text).classes("text-xs hm-muted")
        ui.button("Add your first folder", icon="create_new_folder", on_click=pick_folder) \
            .props("unelevated size=lg").classes("mt-2")


@ui.refreshable
def projects_view() -> None:
    projects = service.projects()
    if not projects:
        onboarding()
        return
    with ui.grid().classes("w-full gap-4 grid-cols-1 lg:grid-cols-2"):
        for p in projects:
            project_card(p)


def activity_row(e: FileEvent, show_project: bool = True) -> None:
    icon, colour = EVENT_STYLE.get(e.event, ("help", "text-grey-7"))
    name, folder = split_path(e.rel_path)
    with ui.row().classes("items-start w-full no-wrap gap-3 py-2"):
        ui.icon(icon, size="20px").classes(f"{colour} mt-[2px]")
        with ui.column().classes("gap-0 grow min-w-0"):
            with ui.row().classes("items-baseline gap-1 no-wrap w-full"):
                ui.label(EVENT_VERBS.get(e.event, e.event.title())).classes("text-sm hm-muted")
                ui.label(name).classes("text-sm font-medium truncate").tooltip(e.rel_path)
            meta = [time_ago(e.at)]
            if folder:
                meta.insert(0, folder)
            if show_project:
                meta.insert(0, e.project_name or "outside a project")
            ui.label(" · ".join(meta)).classes("text-xs hm-muted truncate w-full")


def activity_timeline(events: list[FileEvent], show_project: bool = True) -> None:
    group = None
    for e in events:
        g = day_group(e.at)
        if g != group:
            group = g
            ui.label(g).classes("hm-section mt-3")
        activity_row(e, show_project)


@ui.refreshable
def activity_view() -> None:
    events = service.recent_activity(40)
    if not events:
        with ui.column().classes("items-center w-full py-8 gap-2 hm-muted"):
            ui.icon("hourglass_empty", size="32px")
            ui.label("No changes yet.").classes("text-sm")
            ui.label("Edit a file in a watched folder and it shows up here.").classes("text-xs text-center")
        return
    activity_timeline(events)


def refresh_home() -> None:
    for view in (folders_list, hero_view, projects_view, stats_view, activity_view):
        view.refresh()


@ui.page("/")
def index() -> None:
    page("home")
    with ui.column().classes("w-full max-w-[1400px] mx-auto p-6 gap-5"):
        hero_view()
        stats_view()
        with ui.row().classes("w-full gap-5 no-wrap items-start"):
            with ui.column().classes("grow gap-3 min-w-0"):
                ui.label("Your projects").classes("text-lg font-semibold")
                projects_view()
            with ui.card().classes("w-[360px] shrink-0 p-4 gap-0"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon("history").classes("text-primary")
                    ui.label("What changed").classes("text-lg font-semibold")
                with ui.scroll_area().classes("h-[560px] w-full"):
                    activity_view()
    live_refresh(hero_view, stats_view, projects_view, activity_view)


# ---- project detail ------------------------------------------------------------

@ui.page("/project/{project_id}")
def project_page(project_id: int) -> None:
    page("")
    p = service.project(project_id)
    if p is None:
        with ui.column().classes("items-center w-full mt-24 gap-2 hm-muted"):
            ui.icon("folder_off", size="48px")
            ui.label("This project is no longer being watched.")
            ui.button("Back home", icon="home", on_click=lambda: ui.navigate.to("/")).props("flat")
        return

    @ui.refreshable
    def summary() -> None:
        fresh = service.project(project_id) or p
        health = project_health(fresh.is_git, fresh.git_changed_files)
        with ui.row().classes("items-center gap-2"):
            pill(health.text, health.tone, health.icon)
            pill(plural(fresh.file_count, "file"), "neutral", "description")
            pill(f"changed {time_ago(fresh.last_modified)}", "neutral", "schedule")
            if fresh.is_git:
                pill(fresh.git_branch or "unknown branch", "neutral", "call_split")
            pill(f"{service.index_stats(project_id).files:,} searchable", "neutral", "manage_search")

    @ui.refreshable
    def changes() -> None:
        files = service.git_changes(project_id)
        if not files:
            with ui.row().classes("items-center gap-2 text-green-8"):
                ui.icon("check_circle")
                ui.label("Everything is committed. Nice!")
        for f in files:
            with ui.row().classes("items-center gap-3 no-wrap py-1"):
                ui.badge(status_label(f.status), color="orange-1", text_color="orange-10") \
                    .classes("w-24 justify-center")
                ui.label(f.path).classes("text-sm break-all")

    @ui.refreshable
    def project_tasks() -> None:
        tasks_view.suggestions(service, project_id, project_tasks.refresh)
        tasks_view.board(service, project_id, project_tasks.refresh)

    @ui.refreshable
    def activity() -> None:
        events = service.recent_activity(100, project_id)
        if not events:
            ui.label("No changes recorded yet.").classes("text-sm hm-muted")
        activity_timeline(events, show_project=False)

    letter, bg, fg = avatar(p.name)
    with ui.column().classes("w-full max-w-[1400px] mx-auto p-6 gap-4"):
        ui.button("Home", icon="arrow_back", on_click=lambda: ui.navigate.to("/")) \
            .props("flat dense no-caps").classes("hm-muted")
        with ui.row().classes("items-center gap-4 w-full"):
            ui.label(letter).classes("hm-avatar").style(f"background:{bg};color:{fg};width:56px;height:56px")
            with ui.column().classes("gap-0 grow min-w-0"):
                ui.label(p.name).classes("text-2xl font-bold")
                ui.label(p.path).classes("text-xs hm-muted break-all")
            ui.button("Suggest tasks", icon="auto_awesome",
                      on_click=lambda: tasks_view.suggest_with_claude(
                          service, project_id, project_tasks.refresh)).props("unelevated")
        summary()
        with ui.card().classes("w-full p-0"):
            with ui.tabs().classes("w-full").props("align=left no-caps") as tabs:
                tasks_tab = ui.tab("Tasks", icon="checklist")
                changes_tab = ui.tab("Not committed", icon="difference")
                activity_tab = ui.tab("What changed", icon="history")
                files_tab = ui.tab("Files", icon="account_tree")
            ui.separator()
            with ui.tab_panels(tabs, value=tasks_tab).classes("w-full bg-transparent"):
                with ui.tab_panel(tasks_tab):
                    ui.button("Add task", icon="add",
                              on_click=lambda: tasks_view.edit_dialog(
                                  service, None, project_tasks.refresh, project_id)) \
                        .props("outline").classes("mb-2")
                    project_tasks()
                with ui.tab_panel(changes_tab):
                    if p.is_git:
                        changes()
                    else:
                        ui.label("This project doesn't use Git.").classes("text-sm hm-muted")
                with ui.tab_panel(activity_tab):
                    activity()
                with ui.tab_panel(files_tab):
                    nodes, truncated = build_tree(Path(p.path))
                    if truncated:
                        ui.label("Big project: showing the first 3,000 items.") \
                            .classes("text-xs text-orange-8")
                    ui.tree(nodes, label_key="label").props("dense").classes("w-full")
    live_refresh(summary, changes, activity, project_tasks)


# ---- tasks ---------------------------------------------------------------------

@ui.page("/tasks")
def tasks_page() -> None:
    page("tasks")
    state = {"project": 0}

    @ui.refreshable
    def content() -> None:
        pid = state["project"] or None
        tasks_view.suggestions(service, pid, content.refresh)
        tasks_view.board(service, pid, content.refresh)

    async def suggest() -> None:
        if not state["project"]:
            ui.notify("Pick a project first, then Claude can review it.", type="warning")
            return
        await tasks_view.suggest_with_claude(service, state["project"], content.refresh)

    def pick(e) -> None:
        state["project"] = e.value
        content.refresh()

    with ui.column().classes("w-full max-w-[1400px] mx-auto p-6 gap-4"):
        with ui.row().classes("items-center w-full gap-3"):
            with ui.column().classes("gap-0"):
                ui.label("Tasks").classes("text-2xl font-bold")
                ui.label("Your to-dos, improvements and follow-ups.").classes("text-sm hm-muted")
            ui.space()
            ui.select({0: "All projects", **{p.id: p.name for p in service.projects()}},
                      value=0, on_change=pick).props("dense outlined rounded").classes("w-56")
            ui.button("Add task", icon="add",
                      on_click=lambda: tasks_view.edit_dialog(service, None, content.refresh,
                                                              state["project"] or None)).props("outline")
            ui.button("Suggest with Claude", icon="auto_awesome", on_click=suggest).props("unelevated")
        with ui.row().classes("items-center gap-2 text-xs hm-muted no-wrap"):
            ui.icon("info", size="16px")
            ui.label("Claude's ideas arrive as suggestions. Nothing becomes a to-do until you approve "
                     "it. Use \"Claude Code prompt\" to hand a task to Claude Code.")
        content()
    live_refresh(content)


# ---- ask -----------------------------------------------------------------------

EXAMPLE_QUESTIONS = (
    ("lightbulb", "What does each of my projects do?"),
    ("update", "What changed recently, and what should I follow up on?"),
    ("checklist", "Suggest to-dos and improvements for my projects."),
    ("description", "Summarise the requirements in the docs and PDFs."),
)


@ui.page("/ask")
def ask_page() -> None:
    refresh_claude = shell(service, "ask", folders_list, pick_folder)
    chat = {"assistant": service.new_assistant(), "last": None, "total": None}
    progress: dict = {"label": None, "steps": []}  # shows Claude's current step while it works

    def show_progress() -> None:
        if progress["label"] is not None and progress["steps"]:
            progress["label"].text = progress["steps"][-1] + "..."

    @ui.refreshable
    def meters() -> None:
        usage_bar(chat["last"], chat["total"], service.usage.plan)

    def new_chat() -> None:
        chat.update(assistant=service.new_assistant(), last=None, total=None)
        messages.clear()
        with messages:
            intro()
        meters.refresh()

    def intro() -> None:
        with ui.column().classes("items-center w-full mt-10 gap-3"):
            ui.image("/assets/icon-256.png").classes("w-16 h-16")
            ui.label("What would you like to know?").classes("text-2xl font-bold")
            ui.label("I search and read your watched projects (read-only) and show you "
                     "which files each answer came from.").classes("text-sm hm-muted text-center")
            with ui.grid().classes("grid-cols-1 md:grid-cols-2 gap-3 mt-4 w-full max-w-3xl"):
                for icon, q in EXAMPLE_QUESTIONS:
                    with ui.card().classes("hm-example hm-hover p-4 shadow-none") \
                            .on("click", lambda q=q: send(q)):
                        with ui.row().classes("items-center no-wrap gap-3"):
                            ui.icon(icon).classes("text-primary")
                            ui.label(q).classes("text-sm")

    async def send(question: str | None = None) -> None:
        question = (question or box.value or "").strip()
        if not question:
            return
        box.value = ""
        send_btn.disable()
        if chat["total"] is None and not chat["assistant"].messages:
            messages.clear()
        with messages:
            with ui.row().classes("w-full justify-end"):
                ui.label(question).classes("hm-bubble-user")
            with ui.row().classes("w-full no-wrap items-start gap-3"):
                ui.image("/assets/icon-256.png").classes("w-8 h-8 shrink-0 mt-1")
                bubble = ui.column().classes("hm-bubble-bot gap-1")
                with bubble:
                    with ui.row().classes("items-center gap-2"):
                        ui.spinner("dots", size="md")
                        status = ui.label("Thinking...").classes("text-sm hm-muted")
        scroller.scroll_to(percent=1.0)
        steps: list[str] = []
        progress.update(label=status, steps=steps)
        reply = await run.io_bound(chat["assistant"].ask, question, steps.append)
        progress.update(label=None, steps=[])
        service.record_usage(reply)
        bubble.clear()
        with bubble:
            ui.markdown(reply.text).classes("text-red-8" if reply.error else "")
            if reply.sources:
                with ui.expansion(f"Sources ({len(reply.sources)})", icon="description") \
                        .classes("text-sm w-full").props("dense"):
                    for src in reply.sources[:12]:
                        ui.label(src.label).classes("text-xs break-all")
            if reply.steps:
                with ui.expansion(f"What I looked at ({len(reply.steps)} steps)", icon="travel_explore") \
                        .classes("text-sm w-full").props("dense"):
                    for step in reply.steps:
                        ui.label(step).classes("text-xs break-all")
            answer_footer(reply.usage, len(reply.steps))
        if reply.usage is not None:
            chat["last"] = reply.usage
            chat["total"] = (chat["total"] or Usage()).plus(reply.usage)
        meters.refresh()
        refresh_claude()
        send_btn.enable()
        scroller.scroll_to(percent=1.0)

    with ui.column().classes("w-full max-w-5xl mx-auto px-6 pt-4 pb-3 gap-3 h-screen no-wrap"):
        with ui.row().classes("items-center w-full"):
            with ui.column().classes("gap-0"):
                ui.label("Ask Claude").classes("text-2xl font-bold")
                ui.label(datetime.now().strftime("%A %d %B")).classes("text-xs hm-muted")
            ui.space()
            ui.button("New chat", icon="add_comment", on_click=new_chat).props("outline")
        with ui.scroll_area().classes("grow w-full") as scroller:
            messages = ui.column().classes("w-full gap-4 p-1")
            with messages:
                intro()
        with ui.card().classes("hm-composer w-full p-3 gap-3"):
            with ui.row().classes("w-full items-center no-wrap gap-2"):
                box = ui.input(placeholder="Ask anything about your projects...") \
                    .classes("grow text-base").props("outlined rounded") \
                    .on("keydown.enter", lambda: send())
                send_btn = ui.button(icon="arrow_upward", on_click=lambda: send()) \
                    .props("round unelevated size=md")
            meters()
        ui.label("Read-only: Claude can search and read files in watched folders, but can't change "
                 "anything.").classes("text-xs hm-muted text-center w-full")
    ui.timer(0.5, show_progress)


def run_app(native: bool = True) -> None:
    if native:
        # Window and taskbar icon (Windows uses the .ico).
        app.native.start_args["icon"] = str(ASSETS / "icon.ico")
    ui.run(
        title="Help Me AI",
        favicon=ASSETS / "icon-256.png",
        native=native,
        window_size=(1320, 860) if native else None,
        reload=False,
        show_welcome_message=False,
    )
