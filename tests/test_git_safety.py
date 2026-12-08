import pytest

from helpmeai.git_info import READ_ONLY_COMMANDS, _run_git


@pytest.mark.parametrize("cmd", ["commit", "push", "checkout", "reset", "add", "clean", "init"])
def test_write_commands_are_refused(tmp_path, cmd):
    with pytest.raises(PermissionError):
        _run_git(tmp_path, cmd)


def test_allowlist_is_read_only():
    assert READ_ONLY_COMMANDS == {"rev-parse", "log", "status"}
