"""Token usage per question and the Claude plan limit."""

from datetime import datetime
from types import SimpleNamespace

import claude_agent_sdk
import pytest
from claude_agent_sdk import (AssistantMessage, RateLimitEvent, RateLimitInfo, ResultMessage,
                              TextBlock)

from helpmeai.assistant import subscription as sub
from helpmeai.assistant.chat import Assistant
from helpmeai.assistant.usage import (PlanLimit, Usage, UsageTracker, short_tokens,
                                      usage_from_claude_code)
from helpmeai.config import Settings
from helpmeai.db import Database
from helpmeai.service import WorkspaceService


@pytest.fixture
def service(tmp_path):
    root = tmp_path / "work" / "shop"
    root.mkdir(parents=True)
    (root / "package.json").write_text('{"name": "shop"}')
    s = WorkspaceService(Database(tmp_path / "t.db"))
    s.add_folder(tmp_path / "work")
    return s


def call(inp, out, cr=0, cw=0):
    return {"input_tokens": inp, "output_tokens": out,
            "cache_read_input_tokens": cr, "cache_creation_input_tokens": cw}


def test_usage_adds_calls_and_tracks_context():
    u = Usage()
    u.add_call(call(1000, 200, cr=0, cw=3000))
    u.add_call(call(50, 100, cr=4200, cw=0))
    assert u.total_tokens == 1000 + 200 + 3000 + 50 + 100 + 4200
    assert u.context_tokens == 50 + 4200 + 100        # the last call's view
    assert u.calls == 2
    assert 0 < u.context_fraction < 0.01


def test_usage_from_claude_code_prefers_result_totals():
    result = SimpleNamespace(usage=call(10, 20, cr=30, cw=40), total_cost_usd=0.12,
                             model_usage={"claude-opus-5-5": {"contextWindow": 500_000}})
    u = usage_from_claude_code([call(1, 2, 3, 4)], result)
    assert (u.input_tokens, u.output_tokens, u.cache_read_tokens, u.cache_write_tokens) == (10, 20, 30, 40)
    assert u.context_tokens == 1 + 2 + 3 + 4
    assert u.context_window == 500_000
    assert u.cost_usd == 0.12


def test_plan_limit_text():
    now = datetime(2026, 12, 8, 18, 0)
    resets = int(datetime(2026, 12, 8, 21, 0).timestamp())
    assert PlanLimit("five_hour", utilization=0.234, resets_at=resets).describe(now) == \
        "5-hour limit: 23% used, resets at 21:00"
    assert PlanLimit("seven_day", status="allowed_warning").describe(now) == "Weekly limit: getting close"


def test_tracker_and_short_tokens():
    t = UsageTracker()
    t.record(Usage(input_tokens=5, output_tokens=5), PlanLimit("five_hour", utilization=0.1))
    t.record(Usage(output_tokens=10), None)
    assert t.questions == 2 and t.session_total.total_tokens == 20
    assert t.plan.utilization == 0.1
    assert short_tokens(999) == "999" and short_tokens(12_345) == "12.3k" and short_tokens(2_500_000) == "2.5M"


def test_subscription_reply_has_usage_and_plan(service, monkeypatch):
    def msg(mid, text, usage):
        return AssistantMessage(content=[TextBlock(text)], model="claude-opus-5-5",
                                usage=usage, message_id=mid)

    async def fake_query(prompt, options):
        # Claude Code repeats a call's usage on each content block: count it once.
        yield msg("m1", "Looking...", call(100, 10, cw=2000))
        yield msg("m1", "", call(100, 10, cw=2000))
        yield RateLimitEvent(RateLimitInfo(status="allowed", rate_limit_type="five_hour",
                                           utilization=0.4), uuid="u", session_id="s")
        yield msg("m2", "Answer", call(20, 50, cr=2100))
        yield ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False,
                            num_turns=2, session_id="s1", result="Answer", total_cost_usd=0.01)

    monkeypatch.setattr(claude_agent_sdk, "query", fake_query)
    chat = sub.SubscriptionAssistant(service.tools, Settings())
    reply = chat.ask("hi")
    assert not reply.error and reply.text == "Answer"
    assert reply.usage.calls == 2
    assert reply.usage.total_tokens == 100 + 10 + 2000 + 20 + 50 + 2100
    assert reply.usage.context_tokens == 20 + 50 + 2100
    assert reply.plan.utilization == 0.4
    service.record_usage(reply)
    assert service.usage.questions == 1 and service.usage.plan.kind == "five_hour"


def test_api_key_reply_has_usage(service):
    response = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="Hi")], stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=30, output_tokens=7,
                              cache_read_input_tokens=0, cache_creation_input_tokens=0))
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **k: response)))
    reply = Assistant(service.tools, Settings(provider="api_key"), client=client).ask("hello")
    assert reply.usage.total_tokens == 37 and reply.usage.context_tokens == 37
