"""The usage bar on the Ask page: tokens per question, context, and plan limit."""

from __future__ import annotations

from nicegui import ui

from ..assistant.usage import PlanLimit, Usage, short_tokens


def token_breakdown(u: Usage) -> str:
    parts = [f"New input: {u.input_tokens:,}", f"Written by Claude: {u.output_tokens:,}"]
    if u.cache_read_tokens:
        parts.append(f"Re-read from cache: {u.cache_read_tokens:,}")
    if u.cache_write_tokens:
        parts.append(f"Saved to cache: {u.cache_write_tokens:,}")
    if u.calls:
        parts.append(f"Claude steps: {u.calls}")
    return "\n".join(parts)


def answer_footer(usage: Usage | None, steps: int) -> None:
    """Small line under an answer: tokens used for it."""
    if usage is None or not usage.total_tokens:
        return
    with ui.row().classes("items-center gap-1 text-xs hm-muted mt-1"):
        ui.icon("bolt", size="14px")
        ui.label(f"{short_tokens(usage.total_tokens)} tokens for this answer")
        if steps:
            ui.label(f"· {steps} step{'s' if steps != 1 else ''}")
        ui.icon("info", size="14px").classes("cursor-help").tooltip(token_breakdown(usage)) \
            .props('tooltip-class="whitespace-pre-line"')


def _meter(label: str, value_text: str, fraction: float | None, tooltip: str = "") -> None:
    with ui.column().classes("gap-1 grow basis-0 min-w-[160px]"):
        with ui.row().classes("items-center justify-between w-full no-wrap"):
            ui.label(label).classes("text-xs hm-muted")
            ui.label(value_text).classes("text-xs font-medium")
        if fraction is not None:
            colour = "negative" if fraction > .9 else "warning" if fraction > .7 else "primary"
            bar = ui.linear_progress(max(fraction, 0.01), show_value=False, size="6px", color=colour) \
                .props("rounded").classes("w-full")
            if tooltip:
                bar.tooltip(tooltip)


def usage_bar(last: Usage | None, conversation: Usage | None, plan: PlanLimit | None) -> None:
    """Three meters: this question, the conversation's context, and the plan limit."""
    with ui.row().classes("w-full gap-6 items-end px-1"):
        if last is None:
            _meter("Last question", "no questions yet", None)
        else:
            _meter("Last question", f"{short_tokens(last.total_tokens)} tokens", None)
        ctx = conversation or last
        if ctx is None:
            _meter("Conversation context", "empty", 0.0)
        else:
            _meter("Conversation context",
                   f"{short_tokens(ctx.context_tokens)} of {short_tokens(ctx.context_window)}",
                   ctx.context_fraction,
                   "How much of Claude's memory this chat fills. Start a new chat to reset it.")
        if plan is not None:
            _meter(plan.name, plan.describe().split(": ", 1)[-1], plan.utilization,
                   "Your Claude plan's usage window, as reported by Claude.")
        elif conversation is not None:
            _meter("This chat", f"{short_tokens(conversation.total_tokens)} tokens", None)
