"""Token usage for each question, and how much of the Claude plan is used.

Both backends fill a :class:`Usage` for every answer:

* tokens read and written for that question (all of Claude's steps added up),
* how full the conversation's context window is after the answer,
* the API-equivalent cost (with a subscription you pay your plan, not this).

With a Claude subscription, Claude Code also reports the plan's rate limit
(for example "5-hour limit: 23% used, resets at 21:00"). That arrives as a
:class:`PlanLimit` and is kept by :class:`UsageTracker` so the UI can show it.

Everything here is plain data with no I/O, so it is easy to test.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

# Claude Opus 5.5, Sonnet 5.5 and Haiku 5.5 all have a 1M-token context window.
DEFAULT_CONTEXT_WINDOW = 1_000_000

LIMIT_NAMES = {
    "five_hour": "5-hour limit",
    "seven_day": "Weekly limit",
    "seven_day_opus": "Weekly Opus limit",
    "seven_day_sonnet": "Weekly Sonnet limit",
    "overage": "Extra usage",
}


def _get(obj: Any, key: str) -> int:
    """Read a token count from a dict or an SDK object; missing means 0."""
    value = obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
    return int(value or 0)


@dataclass
class Usage:
    """Tokens used by one question (or a running total)."""

    input_tokens: int = 0          # new input Claude read
    output_tokens: int = 0         # what Claude wrote, including thinking
    cache_read_tokens: int = 0     # input re-read cheaply from the prompt cache
    cache_write_tokens: int = 0    # input saved to the prompt cache
    context_tokens: int = 0        # size of the conversation after the last step
    context_window: int = DEFAULT_CONTEXT_WINDOW
    cost_usd: float | None = None  # API-equivalent price
    calls: int = 0                 # model calls (one per step)

    @property
    def total_tokens(self) -> int:
        return (self.input_tokens + self.output_tokens
                + self.cache_read_tokens + self.cache_write_tokens)

    @property
    def context_fraction(self) -> float:
        if self.context_window <= 0:
            return 0.0
        return min(1.0, self.context_tokens / self.context_window)

    def add_call(self, usage: Any) -> None:
        """Add one model call's ``usage`` (API object or Claude Code dict)."""
        if usage is None:
            return
        inp = _get(usage, "input_tokens")
        out = _get(usage, "output_tokens")
        cr = _get(usage, "cache_read_input_tokens")
        cw = _get(usage, "cache_creation_input_tokens")
        self.input_tokens += inp
        self.output_tokens += out
        self.cache_read_tokens += cr
        self.cache_write_tokens += cw
        self.context_tokens = inp + cr + cw + out
        self.calls += 1

    def plus(self, other: Usage) -> Usage:
        """A running total: this plus ``other`` (context comes from ``other``)."""
        cost = None
        if self.cost_usd is not None or other.cost_usd is not None:
            cost = (self.cost_usd or 0.0) + (other.cost_usd or 0.0)
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cache_read_tokens=self.cache_read_tokens + other.cache_read_tokens,
            cache_write_tokens=self.cache_write_tokens + other.cache_write_tokens,
            context_tokens=other.context_tokens,
            context_window=other.context_window,
            cost_usd=cost,
            calls=self.calls + other.calls,
        )


@dataclass
class PlanLimit:
    """How much of a Claude plan's usage window is used (subscription only)."""

    kind: str | None = None             # five_hour, seven_day, ...
    status: str = "allowed"             # allowed, allowed_warning, rejected
    utilization: float | None = None    # 0.0 - 1.0, when Claude Code reports it
    resets_at: int | None = None        # unix time

    @property
    def name(self) -> str:
        return LIMIT_NAMES.get(self.kind or "", "Plan limit")

    def describe(self, now: datetime | None = None) -> str:
        """Friendly text such as '5-hour limit: 23% used, resets at 21:00'."""
        parts = [self.name + ":"]
        if self.utilization is not None:
            parts.append(f"{round(self.utilization * 100)}% used")
        elif self.status == "rejected":
            parts.append("reached")
        elif self.status == "allowed_warning":
            parts.append("getting close")
        else:
            parts.append("OK")
        if self.resets_at:
            when = datetime.fromtimestamp(self.resets_at)
            today = (now or datetime.now()).date()
            stamp = when.strftime("%H:%M") if when.date() == today else when.strftime("%a %H:%M")
            parts[-1] += ","
            parts.append(f"resets at {stamp}")
        return " ".join(parts)


def usage_from_claude_code(assistant_usages: list[Any], result: Any) -> Usage:
    """Build a Usage from Claude Code's messages for one question.

    ``assistant_usages`` are the ``usage`` dicts of each AssistantMessage, in
    order; ``result`` is the final ResultMessage (or None).
    """
    usage = Usage()
    for u in assistant_usages:
        usage.add_call(u)
    totals = getattr(result, "usage", None)
    if totals:  # the result's totals are authoritative when present
        usage.input_tokens = _get(totals, "input_tokens")
        usage.output_tokens = _get(totals, "output_tokens")
        usage.cache_read_tokens = _get(totals, "cache_read_input_tokens")
        usage.cache_write_tokens = _get(totals, "cache_creation_input_tokens")
    for model in (getattr(result, "model_usage", None) or {}).values():
        window = model.get("contextWindow") if isinstance(model, dict) else None
        if window:
            usage.context_window = int(window)
    usage.cost_usd = getattr(result, "total_cost_usd", None)
    return usage


def plan_limit_from_event(info: Any) -> PlanLimit:
    """Turn Claude Code's RateLimitInfo into a PlanLimit."""
    return PlanLimit(
        kind=getattr(info, "rate_limit_type", None),
        status=getattr(info, "status", None) or "allowed",
        utilization=getattr(info, "utilization", None),
        resets_at=getattr(info, "resets_at", None),
    )


@dataclass
class UsageTracker:
    """App-wide usage: the latest plan limit and today's total tokens."""

    plan: PlanLimit | None = None
    session_total: Usage = field(default_factory=Usage)
    questions: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def record(self, usage: Usage | None, plan: PlanLimit | None = None) -> None:
        with self._lock:
            if usage is not None:
                self.session_total = self.session_total.plus(usage)
                self.questions += 1
            if plan is not None:
                self.plan = replace(plan)


def short_tokens(n: int) -> str:
    """1234 -> '1.2k', 1_500_000 -> '1.5M'."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)
