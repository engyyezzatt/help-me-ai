"""The desktop window, built with NiceGUI.

Pages:

* ``/`` Dashboard: summary tiles, project cards, and a live activity feed.
* ``/project/{id}``: one project's file tree, uncommitted Git changes and
  recent activity.
* ``/ask``: chat with Claude about your projects, with sources.
* ``/tasks``: to-dos, improvements and follow-ups; Claude's suggestions wait
  here for approval. Each project page also has a Tasks tab.

The header has a Settings dialog for the Anthropic API key and model.

Every page has a 2-second timer that asks the service for changed projects
and redraws when ``service.version`` moves. Slow work (scanning, git) runs in
a worker thread with ``run.io_bound`` so the window stays responsive.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from nicegui import app, run, ui

from ..config import Settings, database_path, load_settings, save_settings
from ..db import Database, FileEvent, ProjectRow
from ..filetree import build_tree
from ..git_info import status_label
from ..service import WorkspaceService
from . import tasks_view

ASSETS = Path(__file__).resolve().parent.parent / "assets"
app.add_static_files("/assets", ASSETS)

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


THEME_CSS = """
<style>
  :root { --hm-bg: #f5f6fb; --hm-card: #ffffff; --hm-border: #e6e8f0; }
  body.body--dark { --hm-bg: #12131a; --hm-card: #1c1d26; --hm-border: #2b2d3a; }
  body { font-family: "Segoe UI Variable Text", "Segoe UI", Inter, system-ui, sans-serif;
         background: var(--hm-bg) !important; }
  .q-card { border-radius: 14px !important; background: var(--hm-card);
            box-shadow: 0 1px 2px rgba(20, 20, 50, .06), 0 1px 8px rgba(20, 20, 50, .04) !important;
            border: 1px solid var(--hm-border); }
  .hm-header { background: color-mix(in srgb, var(--hm-card) 85%, transparent) !important;
               backdrop-filter: blur(10px); border-bottom: 1px solid var(--hm-border);
               color: #1f2937; }
  body.body--dark .hm-header { color: #e5e7eb; }
  .hm-nav .q-btn { border-radius: 999px; text-transform: none; font-weight: 500; }
  .hm-nav .hm-active { background: rgba(91, 91, 214, .12); }
  .hm-hover { transition: transform .12s ease, box-shadow .12s ease; }
  .hm-hover:hover { transform: translateY(-2px);
                    box-shadow: 0 6px 20px rgba(60, 60, 140, .14) !important; }
  .hm-tile-icon { width: 40px; height: 40px; border-radius: 12px; display: flex;
                  align-items: center; justify-content: center;
                  background: rgba(91, 91, 214, .12); }
  .q-drawer { background: var(--hm-card) !important; }
  .q-btn { text-transform: none; }
</style>
"""


def apply_theme() -> None:
    """Shared look for every page: font, colours, cards and dark mode."""
    ui.add_head_html(THEME_CSS)
    ui.colors(primary="#5b5bd6", secondary="#8b5cf6", accent="#22c55e")
    ui.dark_mode(load_settings().theme == "dark")


def settings_dialog() -> None:
    """Choose how to reach Claude (subscription or API key), model, effort and theme."""
    current = load_settings()
    with ui.dialog() as dialog, ui.card().classes("w-[520px] max-w-full gap-3"):
        ui.label("Settings").classes("text-lg font-semibold")
        ui.label("Connect to Claude").classes("text-sm font-medium")
        provider = ui.radio({"subscription": "My Claude subscription (recommended)",
                             "api_key": "An Anthropic API key"},
                            value=current.provider).props("dense")
        with ui.column().classes("w-full gap-1").bind_visibility_from(
                provider, "value", value="subscription"):
            ui.label("Uses your Claude plan through Claude Code. Sign in once by double-clicking "
                     "\"Sign in to Claude.bat\" in the Help Me AI folder.").classes("text-xs text-grey-7")
        with ui.column().classes("w-full gap-1").bind_visibility_from(
                provider, "value", value="api_key"):
            key = ui.input("Anthropic API key", value=current.api_key, password=True,
                           password_toggle_button=True).classes("w-full")
            ui.label("Leave empty to use the ANTHROPIC_API_KEY environment variable. The key is "
                     "stored only on this computer.").classes("text-xs text-grey-7")
        model = ui.select(
            {"claude-opus-5-5": "Claude Opus 5.5 (recommended)",
             "claude-sonnet-5-5": "Claude Sonnet 5.5 (faster, cheaper)",
             "claude-haiku-5-5": "Claude Haiku 5.5 (fastest, cheapest)"},
            value=current.model, label="Model").classes("w-full")
        effort = ui.select({"low": "Low", "medium": "Medium", "high": "High"},
                           value=current.effort if current.effort in {"low", "medium", "high"} else "medium",
                           label="Thinking effort").classes("w-full")
        ui.label("Appearance").classes("text-sm font-medium")
        theme = ui.toggle({"light": "Light", "dark": "Dark"}, value=current.theme)

        def save() -> None:
            save_settings(Settings(provider=provider.value, api_key=key.value.strip(),
                                   model=model.value, effort=effort.value, theme=theme.value))
            ui.dark_mode(theme.value == "dark")
            ui.notify("Settings saved. New chats will use them.", type="positive")
            dialog.close()

        with ui.row().classes("justify-end w-full"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Save", on_click=save)
    dialog.open()


def page_header(back: bool = False, active: str = "dashboard") -> None:
    apply_theme()
    with ui.header().classes("hm-header items-center px-4 py-2"):
        if back:
            ui.button(icon="arrow_back", on_click=lambda: ui.navigate.to("/")) \
                .props("flat round").tooltip("Back to dashboard")
        ui.image("/assets/icon-256.png").classes("w-8 h-8")
        ui.label("Help Me AI").classes("text-lg font-semibold mr-6")
        waiting = service.tasks.counts().get("suggested", 0)
        with ui.row().classes("hm-nav gap-1"):
            for key, label, icon, target in (("dashboard", "Dashboard", "space_dashboard", "/"),
                                             ("tasks", "Tasks", "checklist", "/tasks"),
                                             ("ask", "Ask", "forum", "/ask")):
                btn = ui.button(label, icon=icon, on_click=lambda t=target: ui.navigate.to(t)) \
                    .props("flat no-caps")
                if key == active:
                    btn.classes("hm-active")
                if key == "tasks" and waiting:
                    with btn:
                        ui.badge(str(waiting), color="red").props("floating").tooltip(
                            "Suggestions waiting for review")
        ui.space()
        ui.button("Rescan all", icon="refresh", on_click=rescan_all).props("flat")
        ui.button(icon="settings", on_click=settings_dialog).props("flat round").tooltip("Settings")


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
    with ui.card().classes("min-w-32 grow"):
        with ui.row().classes("items-center no-wrap gap-3"):
            with ui.element("div").classes("hm-tile-icon shrink-0"):
                ui.icon(icon, size="sm").classes("text-primary")
            with ui.column().classes("gap-0"):
                ui.label(value).classes("text-2xl font-semibold")
                ui.label(label).classes("text-xs text-grey-7")


@ui.refreshable
def stats_view() -> None:
    s = service.stats()
    with ui.grid().classes("w-full gap-4 grid-cols-3 xl:grid-cols-6"):
        stat_tile("Projects", str(s.projects), "folder_special")
        stat_tile("Git repos", str(s.git_repos), "commit")
        stat_tile("Changes today", str(s.changes_today), "bolt")
        stat_tile("Uncommitted", str(s.uncommitted_files), "pending_actions")
        stat_tile("Indexed files", f"{s.indexed_files:,}", "manage_search")
        stat_tile(f"Open tasks (+{s.suggested_tasks} new)" if s.suggested_tasks else "Open tasks",
                  str(s.open_tasks), "checklist")
    with ui.row().classes("items-center gap-4 text-xs text-grey-7"):
        with ui.row().classes("items-center gap-1"):
            ui.icon("circle", size="10px").classes("text-green-6" if s.watching else "text-grey-5")
            ui.label("Watching for changes" if s.watching else "Not watching")
        with ui.row().classes("items-center gap-1"):
            st = s.indexing
            if st.state == "indexing":
                ui.spinner(size="xs")
                progress = f" ({st.done:,} of {st.total:,} files)" if st.total else ""
                ui.label(f"Indexing {st.project}{progress}")
            else:
                ui.icon("check_circle", size="xs").classes("text-green-6")
                ui.label("Search index up to date")
            if s.index_errors:
                ui.label(f"· {plural(s.index_errors, 'file')} couldn't be read").classes("text-orange-8")


def project_card(p: ProjectRow) -> None:
    with ui.card().classes("w-full cursor-pointer hm-hover") \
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
            with ui.column().classes("gap-1"):
                ui.label("Indexed").classes("text-xs text-grey-7")
                ui.label(f"{service.index_stats(p.id).files:,} files")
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
    with ui.left_drawer(value=True, bordered=True).props("width=300"):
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
    page_header(back=True, active="")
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
    def project_tasks() -> None:
        tasks_view.suggestions(service, project_id, project_tasks.refresh)
        tasks_view.board(service, project_id, project_tasks.refresh)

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
            tasks_tab = ui.tab("Tasks", icon="checklist")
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
            with ui.tab_panel(tasks_tab):
                with ui.row().classes("gap-2 mb-2"):
                    ui.button("Add task", icon="add",
                              on_click=lambda: tasks_view.edit_dialog(service, None, project_tasks.refresh,
                                                                      project_id)).props("outline")
                    ui.button("Suggest tasks with Claude", icon="auto_awesome",
                              on_click=lambda: tasks_view.suggest_with_claude(
                                  service, project_id, project_tasks.refresh))
                project_tasks()
    live_refresh(summary, changes, activity, project_tasks)


# ---- tasks ----------------------------------------------------------------------------

@ui.page("/tasks")
def tasks_page() -> None:
    page_header(active="tasks")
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

    with ui.column().classes("w-full p-4 gap-4"):
        with ui.row().classes("items-center w-full gap-3"):
            ui.label("Tasks").classes("text-2xl font-semibold")
            ui.select({0: "All projects", **{p.id: p.name for p in service.projects()}},
                      value=0, on_change=pick).props("dense outlined").classes("w-56")
            ui.space()
            ui.button("Add task", icon="add",
                      on_click=lambda: tasks_view.edit_dialog(service, None, content.refresh,
                                                              state["project"] or None)).props("outline")
            ui.button("Suggest tasks with Claude", icon="auto_awesome", on_click=suggest)
        ui.label("Claude's ideas arrive as suggestions. Nothing becomes a to-do until you approve "
                 "it, and the app never changes your files: use \"Claude Code prompt\" to hand a "
                 "task to Claude Code.").classes("text-xs text-grey-7")
        content()
    live_refresh(content)


# ---- ask ------------------------------------------------------------------------------

EXAMPLE_QUESTIONS = (
    "What does each of my projects do?",
    "What changed recently, and what should I follow up on?",
    "Suggest to-dos and improvements for my projects.",
    "Summarise the requirements in the docs and PDFs.",
    "Where is the configuration loaded, and how?",
)


@ui.page("/ask")
def ask_page() -> None:
    page_header(active="ask")
    assistant = {"chat": service.new_assistant()}

    def new_chat() -> None:
        assistant["chat"] = service.new_assistant()
        messages.clear()
        with messages:
            intro()

    def intro() -> None:
        with ui.column().classes("items-center w-full mt-8 gap-3 text-grey-8"):
            ui.icon("forum", size="xl").classes("text-primary")
            ui.label("Ask anything about your watched projects.").classes("text-lg")
            ui.label("Claude searches and reads your files (read-only) and tells you "
                     "which files the answer came from.").classes("text-sm text-grey-7")
            with ui.row().classes("gap-2 justify-center"):
                for q in EXAMPLE_QUESTIONS:
                    ui.chip(q, on_click=lambda q=q: send(q)).props("clickable outline color=primary")

    async def send(question: str | None = None) -> None:
        question = (question or box.value or "").strip()
        if not question:
            return
        box.value = ""
        send_btn.disable()
        if not assistant["chat"].messages:
            messages.clear()
        with messages:
            ui.chat_message(question, name="You", sent=True).classes("w-full")
            with ui.chat_message(name="Help Me AI").classes("w-full") as bubble:
                status = ui.label("Thinking...").classes("text-sm text-grey-7")
                spinner = ui.spinner("dots", size="lg")
        steps: list[str] = []

        def on_step(step: str) -> None:
            steps.append(step)

        def show_progress() -> None:
            if steps:
                status.text = steps[-1] + "..."

        timer = ui.timer(0.5, show_progress)
        reply = await run.io_bound(assistant["chat"].ask, question, on_step)
        timer.cancel()
        status.delete()
        spinner.delete()
        with bubble:
            ui.markdown(reply.text).classes("text-red-8" if reply.error else "")
            if reply.sources:
                with ui.expansion(f"Sources ({len(reply.sources)})", icon="description") \
                        .classes("text-sm w-full"):
                    for src in reply.sources[:12]:
                        ui.label(src.label).classes("text-xs break-all")
            if reply.steps:
                with ui.expansion(f"What I looked at ({len(reply.steps)} steps)", icon="checklist") \
                        .classes("text-sm w-full"):
                    for step in reply.steps:
                        ui.label(step).classes("text-xs break-all")
        send_btn.enable()
        scroller.scroll_to(percent=1.0)

    with ui.column().classes("w-full max-w-4xl mx-auto p-4 gap-2 h-[calc(100vh-80px)]"):
        with ui.row().classes("items-center w-full"):
            ui.label("Ask about my projects").classes("text-2xl font-semibold")
            ui.space()
            ui.button("New chat", icon="add_comment", on_click=new_chat).props("flat")
        with ui.scroll_area().classes("grow w-full border border-grey-4 rounded") as scroller:
            messages = ui.column().classes("w-full p-2")
            with messages:
                intro()
        with ui.row().classes("w-full items-center no-wrap"):
            box = ui.input(placeholder="Ask a question about your projects...") \
                .classes("grow").props("outlined dense").on("keydown.enter", lambda: send())
            send_btn = ui.button(icon="send", on_click=lambda: send()).props("round")
        ui.label("Read-only: Claude can search and read files in watched folders, "
                 "but can't change anything.").classes("text-xs text-grey-7")


def run_app(native: bool = True) -> None:
    if native:
        # Window and taskbar icon (Windows uses the .ico).
        app.native.start_args["icon"] = str(ASSETS / "icon.ico")
    ui.run(
        title="Help Me AI",
        favicon=ASSETS / "icon-256.png",
        native=native,
        window_size=(1280, 820) if native else None,
        reload=False,
        show_welcome_message=False,
    )
