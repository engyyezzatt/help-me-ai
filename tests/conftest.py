import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Keep tests from touching the real app data folder."""
    monkeypatch.setenv("HELPMEAI_HOME", str(tmp_path / "appdata"))
