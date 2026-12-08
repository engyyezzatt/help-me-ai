"""Plain-language helpers used by the UI."""

from datetime import datetime, timedelta, timezone

from helpmeai import friendly as f


def test_greeting():
    assert f.greeting(datetime(2026, 1, 1, 8)) == "Good morning"
    assert f.greeting(datetime(2026, 1, 1, 14)) == "Good afternoon"
    assert f.greeting(datetime(2026, 1, 1, 21)) == "Good evening"


def test_time_ago_and_day_group():
    now = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)
    assert f.time_ago((now - timedelta(hours=3)).isoformat(), now) == "3 hours ago"
    assert f.time_ago(now.isoformat(), now) == "just now"
    assert f.day_group(now.isoformat(), now) == "Today"
    assert f.day_group((now - timedelta(days=5)).isoformat(), now) == "Earlier"


def test_project_health():
    assert f.project_health(False, None).tone == "neutral"
    assert f.project_health(True, 0).text == "Everything is committed"
    assert f.project_health(True, 3).text == "3 files not committed yet"


def test_summary_and_paths():
    assert f.summary_sentence(0, 0, 0, 0) == "Add a project folder to get started."
    text = f.summary_sentence(2, 3, 1, 2)
    assert text.startswith("You're keeping an eye on 2 projects, 3 files changed today.")
    assert "1 file waiting to be committed and 2 suggestions" in text
    assert f.split_path("src/app/main.py") == ("main.py", "src/app")
    assert f.split_path("README.md") == ("README.md", "")
    letter, bg, fg = f.avatar("shop-api")
    assert letter == "S" and bg.startswith("#")
