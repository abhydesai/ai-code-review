"""Tests for reading a project's review settings from its base commit or a file."""

import subprocess
from pathlib import Path

import pytest

from ai_code_review.settings import (
    SETTINGS_FILE,
    Settings,
    SettingsError,
    parse_settings,
    read_settings,
    read_settings_file,
)


def _git(repo: Path, *arguments: str) -> str:
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
    quiet = ["-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
    command = ["git", "-C", str(repo), *identity, *quiet, *arguments]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


def _commit(repo: Path, settings_text: str | None) -> str:
    """Commit the repo with this settings file, or with none, and return the commit."""
    if settings_text is not None:
        (repo / SETTINGS_FILE).write_text(settings_text)
    (repo / "code.py").write_text(f"# {settings_text}\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "a change")
    return _git(repo, "rev-parse", "HEAD").strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    return tmp_path


def test_a_project_without_a_settings_file_gets_the_defaults(repo: Path) -> None:
    base = _commit(repo, None)
    assert read_settings(repo, base) == Settings()


def test_settings_come_from_the_base_commit_and_not_from_the_change(repo: Path) -> None:
    base = _commit(repo, "round_cap = 4\n")
    _commit(repo, "round_cap = 99\n")
    assert read_settings(repo, base).round_cap == 4


def test_a_settings_file_added_by_the_change_is_not_read(repo: Path) -> None:
    base = _commit(repo, None)
    _commit(repo, "reviewers = ['a/model-the-change-chose']\n")
    assert read_settings(repo, base) == Settings()


def test_a_base_that_is_not_a_commit_is_refused(repo: Path) -> None:
    _commit(repo, None)
    with pytest.raises(SettingsError, match="not a commit"):
        read_settings(repo, "no-such-commit")


def test_a_settings_file_on_disk_is_read_and_a_missing_one_gives_the_defaults(
    tmp_path: Path,
) -> None:
    path = tmp_path / SETTINGS_FILE
    assert read_settings_file(path) == Settings()
    with pytest.raises(SettingsError, match="is not a file"):
        read_settings_file(path, required=True)
    path.write_text("round_cap = 4\n")
    assert read_settings_file(path, required=True).round_cap == 4


def test_a_setting_the_core_does_not_have_is_refused() -> None:
    with pytest.raises(SettingsError, match="allow_incomplete_review"):
        parse_settings("allow_incomplete_review = true\n")


def test_a_set_value_replaces_its_default_and_leaves_the_others() -> None:
    settings = parse_settings(
        "spending_cap_per_review_usd = 5\nexcluded_paths = ['docs/']\n"
    )
    assert settings.spending_cap_per_review_usd == 5.0
    assert settings.excluded_paths == ("docs/",)
    assert settings.round_cap == Settings().round_cap


@pytest.mark.parametrize(
    "text",
    [
        "round_cap = 'six'\n",
        "round_cap = true\n",
        "round_cap = 2.5\n",
        "reviewers = 'one/model'\n",
        "reviewers = []\n",
        "reviewers = ['']\n",
        "verifier = ''\n",
        "critical_evidence = ['a_model_said_so']\n",
        "round_warning = 7\n",
        "round_warning = 0\n",
        "spending_cap_per_review_usd = 0\n",
        "max_suggestions_per_round = -1\n",
        "this is not toml\n",
    ],
)
def test_a_value_the_core_cannot_use_is_refused(text: str) -> None:
    with pytest.raises(SettingsError):
        parse_settings(text)
