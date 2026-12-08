"""The look shared by every page: theme, sidebar, Claude status and settings.

``shell(service, active)`` draws the left sidebar (navigation, watched
folders, Claude connection and usage, settings) and applies the theme. Pages
then draw their own content.
"""

from __future__ import annotations

from typing import Awaitable, Callable

from nicegui import run, ui

from ..assistant.claude_login import SignInStatus, sign_in_status, start_sign_in
from ..assistant.usage import short_tokens
from ..config import Settings, load_settings, save_settings
from ..service import WorkspaceService

THEME_CSS = """
<style>
  :root { --hm-bg: #f6f7fb; --hm-card: #ffffff; --hm-border: #e8eaf2; --hm-muted: #6b7280;
          --hm-side: #fbfbfe; --hm-accent: #5b5bd6; --hm-accent-soft: rgba(91, 91, 214, .10); }
  body.body--dark { --hm-bg: #111218; --hm-card: #1b1c24; --hm-border: #2a2c38; --hm-muted: #9ca3af;
                    --hm-side: #15161d; --hm-accent-soft: rgba(129, 140, 248, .16); }
  body { font-family: "Segoe UI Variable Text", "Segoe UI", Inter, system-ui, sans-serif;
         background: var(--hm-bg) !important; font-size: 14px; }
  .q-card { border-radius: 16px !important; background: var(--hm-card);
            box-shadow: 0 1px 2px rgba(20, 20, 50, .05) !important; border: 1px solid var(--hm-border); }
  .q-btn { text-transform: none; border-radius: 10px; font-weight: 500; }
  .hm-muted { color: var(--hm-muted); }
  .hm-side { background: var(--hm-side) !important; border-right: 1px solid var(--hm-border); }
  .hm-nav-item { display: flex; align-items: center; gap: 12px; padding: 9px 12px; border-radius: 12px;
                 cursor: pointer; color: inherit; font-weight: 500; transition: background .12s; }
  .hm-nav-item:hover { background: var(--hm-accent-soft); }
  .hm-nav-item.active { background: var(--hm-accent-soft); color: var(--hm-accent); }
  body.body--dark .hm-nav-item.active { color: #a5b4fc; }
  .hm-section { font-size: 11px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase;
                color: var(--hm-muted); }
  .hm-hover { transition: transform .12s ease, box-shadow .12s ease; }
  .hm-hover:hover { transform: translateY(-2px); box-shadow: 0 8px 24px rgba(60, 60, 140, .12) !important; }
  .hm-hero { background: linear-gradient(120deg, #5b5bd6 0%, #8b5cf6 60%, #a855f7 100%) !important;
             color: white; border: none !important; }
  .hm-hero .hm-muted { color: rgba(255, 255, 255, .85); }
  .hm-tile-icon { width: 44px; height: 44px; border-radius: 14px; display: flex;
                  align-items: center; justify-content: center; flex-shrink: 0; }
  .hm-avatar { width: 44px; height: 44px; border-radius: 14px; display: flex; align-items: center;
               justify-content: center; font-weight: 700; font-size: 18px; flex-shrink: 0; }
  .hm-pill { display: inline-flex; align-items: center; gap: 4px; padding: 2px 10px; border-radius: 999px;
             font-size: 12px; font-weight: 500; }
  .hm-good { background: #dcfce7; color: #166534; }
  .hm-warn { background: #ffedd5; color: #9a3412; }
  .hm-neutral { background: #f1f5f9; color: #475569; }
  body.body--dark .hm-good { background: rgba(34, 197, 94, .15); color: #86efac; }
  body.body--dark .hm-warn { background: rgba(249, 115, 22, .15); color: #fdba74; }
  body.body--dark .hm-neutral { background: rgba(148, 163, 184, .15); color: #cbd5e1; }
  .hm-bubble-user { background: var(--hm-accent); color: white; border-radius: 18px 18px 4px 18px;
                    padding: 10px 14px; max-width: 75%; white-space: pre-wrap; }
  .hm-bubble-bot { background: var(--hm-card); border: 1px solid var(--hm-border);
                   border-radius: 18px 18px 18px 4px; padding: 12px 16px; max-width: 85%; }
  .hm-composer { border-radius: 18px !important; }
  .hm-composer .q-field__control { border-radius: 14px; }
  .hm-example { cursor: pointer; }
  .q-drawer { background: var(--hm-side) !important; }
  .hm-scroll::-webkit-scrollbar { width: 8px; }
  .hm-scroll::-webkit-scrollbar-thumb { background: var(--hm-border); border-radius: 8px; }
</style>
"""

# Sign-in state is checked once (it runs Claude Code) and on demand.
_claude: dict[str, SignInStatus | None] = {"status": None}


def apply_theme() -> None:
    ui.add_head_html(THEME_CSS)
    ui.colors(primary="#5b5bd6", secondary="#8b5cf6", accent="#22c55e",
              positive="#16a34a", negative="#dc2626", warning="#f59e0b")
    ui.dark_mode(load_settings().theme == "dark")


def settings_dialog() -> None:
    """Choose how to reach Claude (subscription or API key), model, effort and theme."""
    current = load_settings()
    with ui.dialog() as dialog, ui.card().classes("w-[520px] max-w-full gap-3 p-6"):
        with ui.row().classes("items-center gap-2"):
            ui.icon("settings", size="sm").classes("text-primary")
            ui.label("Settings").classes("text-lg font-semibold")
        ui.label("How should Help Me AI talk to Claude?").classes("font-medium mt-2")
        provider = ui.radio({"subscription": "With my Claude subscription (recommended)",
                             "api_key": "With an Anthropic API key"},
                            value=current.provider).props("dense")
        with ui.column().classes("w-full gap-1").bind_visibility_from(
                provider, "value", value="subscription"):
            ui.label("Uses your Claude plan, like Claude Code. Sign in once with the "
                     "\"Sign in to Claude\" button in the sidebar.").classes("text-xs hm-muted")
        with ui.column().classes("w-full gap-1").bind_visibility_from(
                provider, "value", value="api_key"):
            key = ui.input("Anthropic API key", value=current.api_key, password=True,
                           password_toggle_button=True).classes("w-full").props("outlined dense")
            ui.label("Stored only on this computer.").classes("text-xs hm-muted")
        model = ui.select(
            {"claude-opus-5-5": "Claude Opus 5.5 (smartest, recommended)",
             "claude-sonnet-5-5": "Claude Sonnet 5.5 (faster, uses less of your plan)",
             "claude-haiku-5-5": "Claude Haiku 5.5 (fastest, uses the least)"},
            value=current.model, label="Model").classes("w-full").props("outlined dense")
        effort = ui.select({"low": "Quick", "medium": "Balanced", "high": "Thorough"},
                           value=current.effort if current.effort in {"low", "medium", "high"} else "medium",
                           label="How hard Claude thinks").classes("w-full").props("outlined dense")
        ui.label("Appearance").classes("font-medium mt-2")
        theme = ui.toggle({"light": "☀ Light", "dark": "☾ Dark"}, value=current.theme)

        def save() -> None:
            save_settings(Settings(provider=provider.value, api_key=key.value.strip(),
                                   model=model.value, effort=effort.value, theme=theme.value))
            ui.dark_mode(theme.value == "dark")
            ui.notify("Saved. New chats will use these settings.", type="positive")
            dialog.close()

        with ui.row().classes("justify-end w-full mt-2"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Save", on_click=save).props("unelevated")
    dialog.open()


def nav_item(label: str, icon: str, target: str, active: bool, badge: int = 0) -> None:
    with ui.element("div").classes("hm-nav-item" + (" active" if active else "")) \
            .on("click", lambda: ui.navigate.to(target)):
        ui.icon(icon, size="20px")
        ui.label(label).classes("grow")
        if badge:
            ui.badge(str(badge), color="red").props("rounded").tooltip("Suggestions waiting for review")


def claude_panel(service: WorkspaceService) -> Callable[[], None]:
    """Sidebar card: is Claude connected, and how much has been used."""

    @ui.refreshable
    def panel() -> None:
        settings = load_settings()
        with ui.card().classes("w-full p-3 gap-2 shadow-none"):
            with ui.row().classes("items-center gap-2 no-wrap w-full"):
                ui.image("/assets/icon-256.png").classes("w-6 h-6")
                ui.label("Claude").classes("font-semibold grow")
                if settings.provider == "api_key":
                    ui.html('<span class="hm-pill hm-neutral">API key</span>', sanitize=False)
                else:
                    status = _claude["status"]
                    if status is None:
                        ui.spinner(size="xs")
                    elif status.signed_in:
                        ui.html('<span class="hm-pill hm-good">● Connected</span>', sanitize=False) \
                            .tooltip(status.email or status.detail)
                    else:
                        ui.html('<span class="hm-pill hm-warn">Not signed in</span>', sanitize=False)
            status = _claude["status"]
            if settings.provider == "subscription" and status is not None and not status.signed_in:
                ui.label("Sign in once with your Claude account to ask questions.") \
                    .classes("text-xs hm-muted")
                ui.button("Sign in to Claude", icon="login", on_click=sign_in) \
                    .props("unelevated dense").classes("w-full")
            elif settings.provider == "subscription" and status is not None and status.signed_in:
                ui.label(status.detail).classes("text-xs hm-muted")
            plan = service.usage.plan
            if plan is not None:
                ui.label(plan.describe()).classes("text-xs")
                if plan.utilization is not None:
                    colour = "negative" if plan.utilization > .9 else "warning" if plan.utilization > .7 else "primary"
                    ui.linear_progress(plan.utilization, show_value=False, size="6px", color=colour) \
                        .props("rounded")
            total = service.usage.session_total
            if service.usage.questions:
                ui.label(f"This session: {short_tokens(total.total_tokens)} tokens · "
                         f"{service.usage.questions} question{'s' if service.usage.questions != 1 else ''}") \
                    .classes("text-xs hm-muted")

    async def check() -> None:
        if load_settings().provider != "subscription":
            return
        _claude["status"] = await run.io_bound(sign_in_status)
        panel.refresh()

    async def sign_in() -> None:
        try:
            start_sign_in()
        except (OSError, PermissionError) as exc:
            ui.notify(f"Couldn't start the sign-in: {exc}", type="negative")
            return
        ui.notify("A sign-in window opened. Finish signing in in your browser, then come back here.",
                  type="info", timeout=8000)
        for _ in range(40):  # check every 3 seconds for up to 2 minutes
            await _sleep(3)
            status = await run.io_bound(sign_in_status)
            if status.signed_in:
                _claude["status"] = status
                panel.refresh()
                ui.notify("You're signed in to Claude.", type="positive")
                return

    panel()
    ui.timer(10.0, panel.refresh)  # keep usage up to date
    if _claude["status"] is None or not _claude["status"].signed_in:
        ui.timer(0.1, check, once=True)
    return panel.refresh


async def _sleep(seconds: float) -> None:
    import asyncio
    await asyncio.sleep(seconds)


def shell(service: WorkspaceService, active: str,
          folders_view: Callable[[], None] | None = None,
          on_add_folder: Callable[[], Awaitable[None]] | None = None) -> Callable[[], None]:
    """Theme plus the left sidebar. ``folders_view`` draws the watched folders.

    Returns a function that redraws the Claude panel (call it after a question).
    """
    apply_theme()
    waiting = service.tasks.counts().get("suggested", 0)
    with ui.left_drawer(value=True, fixed=True).props("width=260").classes("hm-side p-4 gap-1"):
        with ui.column().classes("w-full h-full no-wrap gap-1"):
            with ui.row().classes("items-center gap-3 no-wrap mb-4 cursor-pointer") \
                    .on("click", lambda: ui.navigate.to("/")):
                ui.image("/assets/icon-256.png").classes("w-10 h-10")
                with ui.column().classes("gap-0"):
                    ui.label("Help Me AI").classes("text-lg font-bold leading-tight")
                    ui.label("Your project companion").classes("text-xs hm-muted")
            nav_item("Home", "home", "/", active == "home")
            nav_item("Tasks", "checklist", "/tasks", active == "tasks", waiting)
            nav_item("Ask Claude", "forum", "/ask", active == "ask")

            if folders_view is not None:
                with ui.row().classes("items-center w-full mt-6 mb-1 no-wrap"):
                    ui.label("Watched folders").classes("hm-section grow")
                    if on_add_folder is not None:
                        ui.button(icon="add", on_click=on_add_folder) \
                            .props("flat dense round size=sm color=primary").tooltip("Add a folder")
                folders_view()

            ui.space()
            refresh_claude = claude_panel(service)
            with ui.row().classes("items-center w-full no-wrap gap-1 mt-2"):
                ui.button("Settings", icon="tune", on_click=settings_dialog) \
                    .props("flat dense no-caps").classes("grow justify-start")
                dark = ui.dark_mode(load_settings().theme == "dark")

                def toggle_dark() -> None:
                    s = load_settings()
                    s.theme = "light" if s.theme == "dark" else "dark"
                    save_settings(s)
                    dark.set_value(s.theme == "dark")

                ui.button(icon="dark_mode", on_click=toggle_dark) \
                    .props("flat dense round").tooltip("Light / dark")
            with ui.row().classes("items-center no-wrap gap-1 text-xs hm-muted"):
                ui.icon("lock", size="14px")
                ui.label("Read-only: your files are never changed.")
    return refresh_claude
