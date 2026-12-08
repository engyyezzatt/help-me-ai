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
