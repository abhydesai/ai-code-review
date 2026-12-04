"""Tests the install step and the test launcher against a made-up `docker` command."""

import shlex
from pathlib import Path

import pytest

from ai_code_review.test_runs import TIME_LIMIT_VARIABLE
from github_wrapper.install_test_dependencies import (
    InstallFailed,
    install_test_dependencies,
)
from github_wrapper.run_test_in_container import main, run_test_in_container
from github_wrapper.test_containers import DEPENDENCIES_VARIABLE, NODE_IMAGE, UV_IMAGE
from tests.temporary_git_repo import commit_files, git, start_repo

PYTEST = ["uv", "run", "pytest", "check_it.py"]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "checkout").mkdir()
    return start_repo(tmp_path / "checkout")


@pytest.fixture
def docker_calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Put a made-up `docker` first on the path; return the file its calls are noted in.

    It notes one line for each call and then does what `MADE_UP_DOCKER_DOES` says.
    """
    noted = tmp_path / "docker-calls"
    noted.touch()
    folder = tmp_path / "bin"
    folder.mkdir()
    docker = folder / "docker"
    docker.write_text(
        f'#!/bin/sh\necho "$*" >> {shlex.quote(str(noted))}\n'
        'if [ "$1" = run ]; then eval "$MADE_UP_DOCKER_DOES"; fi\n'
    )
    docker.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin", prepend=":")
    monkeypatch.setenv("MADE_UP_DOCKER_DOES", "exit 0")
    return noted


def _installed(tmp_path: Path, side: str, packages: str = ".venv") -> Path:
    """Make the folder an install would leave for the side, with its packages folder."""
    installed = tmp_path / "installed"
    (installed / side / "code" / packages).mkdir(parents=True)
    return installed


def test_each_side_gets_its_own_code_and_install_and_the_base_is_the_merge_base(
    repo: Path, tmp_path: Path, docker_calls: Path
) -> None:
    commit_files(repo, {"app.py": "a = 1\n", "uv.lock": "one\n"})
    git(repo, "checkout", "-q", "-b", "change")
    head = commit_files(repo, {"uv.lock": "two\n"})
    git(repo, "checkout", "-q", "main")
    base_tip = commit_files(repo, {"added_on_main_later.py": "b = 2\n"})
    out = tmp_path / "installed"
    install_test_dependencies(repo, base_tip, head, out)
    assert (out / "head" / "code" / "uv.lock").read_text() == "two\n"
    assert (out / "base" / "code" / "uv.lock").read_text() == "one\n"
    assert not (out / "base" / "code" / "added_on_main_later.py").exists()
    head_call, base_call = docker_calls.read_text().splitlines()
    assert f"{out}/head/code:/work" in head_call
    assert f"{out}/base/code:/work" in base_call
    assert base_call.endswith(f"{UV_IMAGE} uv sync --frozen --link-mode copy")


def test_sides_with_the_same_lock_files_share_one_install(
    repo: Path, tmp_path: Path, docker_calls: Path
) -> None:
    base = commit_files(repo, {"app.js": "a\n", "package-lock.json": "{}\n"})
    head = commit_files(repo, {"app.js": "b\n"})
    out = tmp_path / "installed"
    install_test_dependencies(repo, base, head, out)
    (call,) = docker_calls.read_text().splitlines()
    assert call.endswith(f"{NODE_IMAGE} npm ci --ignore-scripts")
    assert (out / "base").resolve() == (out / "head").resolve()


def test_an_install_that_fails_is_an_error(
    repo: Path, tmp_path: Path, docker_calls: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = commit_files(repo, {"uv.lock": "one\n"})
    monkeypatch.setenv("MADE_UP_DOCKER_DOES", "exit 2")
    with pytest.raises(InstallFailed, match="uv sync"):
        install_test_dependencies(repo, base, base, tmp_path / "installed")


def test_a_test_runs_with_no_network_and_its_sides_packages_read_only(
    tmp_path: Path, docker_calls: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installed = _installed(tmp_path, "base")
    copy = tmp_path / "copy"
    copy.mkdir()
    monkeypatch.setenv(DEPENDENCIES_VARIABLE, str(installed))
    monkeypatch.setenv("MADE_UP_DOCKER_DOES", "exit 1")
    assert run_test_in_container("base", PYTEST, copy) == 1
    (call,) = docker_calls.read_text().splitlines()
    assert "--network none" in call
    assert f"{copy}:/work " in call
    assert f"{installed}/base/code/.venv:/work/.venv:ro" in call
    assert "node_modules" not in call
    assert call.endswith(f"{UV_IMAGE} uv run pytest check_it.py")


def test_a_vitest_run_gets_the_node_image_and_its_sides_node_modules(
    tmp_path: Path, docker_calls: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installed = _installed(tmp_path, "head", "node_modules")
    copy = tmp_path / "copy"
    copy.mkdir()
    monkeypatch.setenv(DEPENDENCIES_VARIABLE, str(installed))
    assert run_test_in_container("head", ["npx", "vitest", "run", "a.test.js"], copy) == 0
    (call,) = docker_calls.read_text().splitlines()
    assert f"{installed}/head/code/node_modules:/work/node_modules:ro" in call
    assert call.endswith(f"{NODE_IMAGE} npx vitest run a.test.js")
    assert (copy / "node_modules").is_dir()


def test_an_install_folder_given_as_a_relative_path_is_written_where_it_was_asked(
    repo: Path, tmp_path: Path, docker_calls: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = commit_files(repo, {"uv.lock": "one\n"})
    monkeypatch.chdir(tmp_path)
    install_test_dependencies(repo, base, base, Path("installed"))
    assert (tmp_path / "installed" / "head" / "code" / "uv.lock").is_file()
    assert not (repo / "installed").exists()


def test_a_test_still_running_near_the_time_limit_is_stopped_and_is_not_a_failed_test(
    tmp_path: Path, docker_calls: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(DEPENDENCIES_VARIABLE, str(_installed(tmp_path, "head")))
    monkeypatch.setenv(TIME_LIMIT_VARIABLE, "1")
    monkeypatch.setenv("MADE_UP_DOCKER_DOES", "exec sleep 30")
    assert run_test_in_container("head", PYTEST, tmp_path) not in (0, 1)
    run, kill = docker_calls.read_text().splitlines()
    container = run.split("--name ")[1].split()[0]
    assert kill == f"kill {container}"


def test_a_command_no_image_runs_is_reported_as_a_run_that_could_not_be_made(
    tmp_path: Path, docker_calls: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(DEPENDENCIES_VARIABLE, str(_installed(tmp_path, "head")))
    assert run_test_in_container("head", ["make", "test"], tmp_path) == 125
    assert docker_calls.read_text() == ""


def test_a_side_with_no_install_is_reported_as_a_run_that_could_not_be_made(
    tmp_path: Path, docker_calls: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(DEPENDENCIES_VARIABLE, str(_installed(tmp_path, "head")))
    assert run_test_in_container("base", PYTEST, tmp_path) == 125
    for not_a_full_path in ("", "installed"):
        monkeypatch.setenv(DEPENDENCIES_VARIABLE, not_a_full_path)
        monkeypatch.chdir(tmp_path)
        assert run_test_in_container("head", PYTEST, tmp_path) == 125
    assert docker_calls.read_text() == ""


def test_a_launcher_that_breaks_does_not_leave_with_the_code_of_a_failed_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(DEPENDENCIES_VARIABLE, str(_installed(tmp_path, "head")))
    monkeypatch.setenv("PATH", str(tmp_path / "no-docker-here"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["launcher", "head", *PYTEST])
    assert main() == 125
