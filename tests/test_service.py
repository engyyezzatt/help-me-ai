import pytest

from helpmeai.db import Database
from helpmeai.service import WorkspaceService


@pytest.fixture
def service(tmp_path):
    return WorkspaceService(Database(tmp_path / "test.db"))


def test_add_scan_and_remove_folder(tmp_path, service):
    root = tmp_path / "work"
    (root / "proj").mkdir(parents=True)
    (root / "proj" / "pyproject.toml").write_text("")

    folder = service.add_folder(root)
    assert [p.name for p in service.projects()] == ["proj"]

    service.add_folder(root)  # adding twice does nothing
    assert len(service.folders()) == 1

    service.remove_folder(folder.id)
    assert service.folders() == [] and service.projects() == []
    assert (root / "proj" / "pyproject.toml").exists()  # files untouched


def test_rejects_missing_folder(tmp_path, service):
    with pytest.raises(ValueError):
        service.add_folder(tmp_path / "nope")


def test_scanning_does_not_write_to_watched_folder(tmp_path, service):
    root = tmp_path / "work"
    (root / "p").mkdir(parents=True)
    (root / "p" / "package.json").write_text("{}")
    before = sorted(str(p) for p in root.rglob("*"))
    service.add_folder(root)
    service.rescan_all()
    assert sorted(str(p) for p in root.rglob("*")) == before


def test_stats_and_activity(tmp_path, service):
    root = tmp_path / "work"
    (root / "p").mkdir(parents=True)
    (root / "p" / "go.mod").write_text("")
    service.add_folder(root)
    service.recorder.record("modified", str(root / "p" / "main.go"))
    s = service.stats()
    assert (s.projects, s.changes_today, s.watching) == (1, 1, False)
    assert service.recent_activity()[0].project_name == "p"


def test_watching_does_not_write_to_watched_folder(tmp_path, service):
    root = tmp_path / "work"
    (root / "p").mkdir(parents=True)
    (root / "p" / "package.json").write_text("{}")
    service.add_folder(root)
    service.start_watching()
    try:
        service.recorder.record("modified", str(root / "p" / "package.json"))
        service.refresh_dirty_projects()
        service.git_changes(service.projects()[0].id)
    finally:
        service.stop_watching()
    assert sorted(p.name for p in root.rglob("*")) == ["p", "package.json"]
