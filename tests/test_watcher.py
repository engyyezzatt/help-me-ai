import shutil
import subprocess
import time
from pathlib import Path

import pytest

from helpmeai.db import Database
from helpmeai.service import WorkspaceService
from helpmeai.watcher import ChangeRecorder, is_ignored


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture
def setup(tmp_path):
    root = tmp_path / "work"
    (root / "proj" / "src").mkdir(parents=True)
    (root / "proj" / "pyproject.toml").write_text("")
    db = Database(tmp_path / "t.db")
    service = WorkspaceService(db)
    service.add_folder(root)
    return root, db, service


@pytest.mark.parametrize("path,ignored", [
    ("C:/p/node_modules/x.js", True),
    ("C:/p/.git/index", True),
    ("C:/p/~$report.docx", True),
    ("C:/p/main.py.swp", True),
    ("C:/p/file.tmp", True),
    ("C:/p/src/main.py", False),
    ("C:/p/docs/spec.pdf", False),
])
def test_is_ignored(path, ignored):
    assert is_ignored(path) is ignored


def test_records_event_against_project(setup):
    root, db, _ = setup
    clock = FakeClock()
    rec = ChangeRecorder(db, clock=clock)
    assert rec.record("modified", str(root / "proj" / "src" / "app.py"))
    [event] = db.recent_events()
    assert event.project_name == "proj"
    assert Path(event.rel_path) == Path("src/app.py")
    assert event.event == "modified"
    assert rec.take_dirty_projects() == {event.project_id}
    assert rec.take_dirty_projects() == set()


def test_debounces_bursts(setup):
    root, db, _ = setup
    clock = FakeClock()
    rec = ChangeRecorder(db, clock=clock)
    f = str(root / "proj" / "a.py")
    assert rec.record("modified", f)
    clock.t = 0.5
    assert not rec.record("modified", f)  # same burst
    assert rec.record("deleted", f)  # different kind is kept
    clock.t = 5
    assert rec.record("modified", f)  # later edit is kept
    assert len(db.recent_events()) == 3


def test_moved_uses_destination(setup):
    root, db, _ = setup
    rec = ChangeRecorder(db, clock=FakeClock())
    rec.record("moved", str(root / "proj" / "old.py"), str(root / "proj" / "new.py"))
    assert db.recent_events()[0].rel_path == "new.py"


def test_ignored_and_outside_files(setup, tmp_path):
    root, db, _ = setup
    rec = ChangeRecorder(db, clock=FakeClock())
    assert not rec.record("modified", str(root / "proj" / "node_modules" / "x.js"))
    assert rec.record("created", str(tmp_path / "elsewhere.txt"))
    [event] = db.recent_events()
    assert event.project_id is None


def test_events_survive_rescan(setup):
    root, db, service = setup
    rec = ChangeRecorder(db, clock=FakeClock())
    rec.record("modified", str(root / "proj" / "a.py"))
    service.rescan_all()
    assert len(db.recent_events()) == 1


def test_live_watcher_picks_up_real_changes(setup):
    root, db, service = setup
    service.start_watching()
    try:
        assert service.watcher.running
        time.sleep(0.5)
        (root / "proj" / "src" / "new_file.py").write_text("print('hi')")
        deadline = time.time() + 10
        while time.time() < deadline and not db.recent_events():
            time.sleep(0.1)
        events = db.recent_events()
        assert any(e.rel_path.endswith("new_file.py") for e in events)
        assert service.version > 0
        assert service.refresh_dirty_projects() == 1
        assert service.projects()[0].file_count == 2
    finally:
        service.stop_watching()


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_refresh_updates_git_counts(setup):
    root, db, service = setup
    repo = root / "proj"
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    run("init", "-b", "main")
    run("-c", "user.name=t", "-c", "user.email=t@t", "add", ".")
    run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "init")
    service.rescan_all()
    assert service.projects()[0].git_changed_files == 0

    (repo / "b.py").write_text("x")
    ChangeRecorder.record(service.recorder, "created", str(repo / "b.py"))
    service.refresh_dirty_projects()
    p = service.projects()[0]
    assert p.git_changed_files == 1
    [changed] = service.git_changes(p.id)
    assert changed.status == "??" and changed.path == "b.py"


def test_modified_right_after_created_is_merged(setup):
    root, db, _ = setup
    clock = FakeClock()
    rec = ChangeRecorder(db, clock=clock)
    f = str(root / "proj" / "new.py")
    assert rec.record("created", f)
    clock.t = 0.1
    assert not rec.record("modified", f)
    clock.t = 5
    assert rec.record("modified", f)
    assert [e.event for e in db.recent_events()] == ["modified", "created"]
