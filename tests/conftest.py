"""Keep every test hermetic from the developer's own git setup.

Several tests build throwaway repos and run `git commit` / `git tag`. A maintainer's global config can turn those
into signed operations (tag.gpgSign, commit.gpgSign with an SSH agent or 1Password prompt) or open an editor. Under
captured output nothing can answer, so the suite hangs. Point git at an empty global config and ignore the system one.
"""
import pytest


@pytest.fixture(autouse=True)
def _hermetic_git(tmp_path_factory, monkeypatch):
    empty = tmp_path_factory.getbasetemp() / "empty.gitconfig"
    empty.touch()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")
    monkeypatch.setenv("GIT_EDITOR", "true")
    for key in ("GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS"):
        monkeypatch.delenv(key, raising=False)
