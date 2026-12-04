"""Installs a change's dependencies for the base and for the head, each in a container.

The install has the network and none of the job's environment. The test launcher then
mounts what was installed, read-only, into containers that have no network.
"""

import argparse
import subprocess
import sys
from pathlib import Path

from ai_code_review.run_git import run_git
from ai_code_review.test_runs import CannotRunTests, copy_commit
from github_wrapper.test_containers import (
    CODE_IN_CONTAINER,
    NODE_IMAGE,
    PYTHON_IN_CONTAINER,
    UV_IMAGE,
    docker_run,
    mount,
)

LOCK_FILES = ("uv.lock", "package-lock.json")


class InstallFailed(Exception):
    """The dependencies of one side could not be installed."""


def install_test_dependencies(checkout: Path, base: str, head: str, out: Path) -> None:
    """Write `out/head` and `out/base`, each with its side's code and what it installs.

    The base side is the commit where the change left the base branch, because that is
    where the core runs base-side tests.
    """
    # Git is run inside the checkout, where a relative path would name another folder.
    out = out.resolve()
    failed, merge_base = run_git(checkout, "merge-base", base, head)
    if failed:
        raise InstallFailed(
            f"no common commit of {base} and {head} was found; the checkout needs "
            "its full history"
        )
    merge_base = merge_base.strip()
    out.mkdir(parents=True, exist_ok=True)
    _install_side(checkout, head, out / "head")
    if _lock_files(checkout, merge_base) == _lock_files(checkout, head):
        (out / "base").symlink_to("head")
    else:
        _install_side(checkout, merge_base, out / "base")


def _lock_files(checkout: Path, commit: str) -> list[str | None]:
    """Return the text of each lock file at the commit, None for one it does not have."""
    texts: list[str | None] = []
    for name in LOCK_FILES:
        failed, text = run_git(checkout, "show", f"{commit}:{name}")
        texts.append(None if failed else text)
    return texts


def _install_side(checkout: Path, commit: str, folder: Path) -> None:
    """Copy the commit's files into the folder and install beside them."""
    code, python = folder / "code", folder / "python"
    for made in (code, python):
        made.mkdir(parents=True)
    try:
        copy_commit(checkout, commit, code, folder / "index")
    except CannotRunTests as error:
        raise InstallFailed(str(error)) from error
    mounts = [*mount(code, CODE_IN_CONTAINER), *mount(python, PYTHON_IN_CONTAINER)]
    installs = {
        "uv.lock": [UV_IMAGE, "uv", "sync", "--frozen", "--link-mode", "copy"],
        "package-lock.json": [NODE_IMAGE, "npm", "ci", "--ignore-scripts"],
    }
    for lock_file, command in installs.items():
        if not (code / lock_file).is_file():
            continue
        done = subprocess.run([*docker_run(*mounts), *command], check=False)
        if done.returncode:
            raise InstallFailed(
                f"`{' '.join(command[1:])}` left with {done.returncode} at {commit}"
            )


def main() -> int:
    """Install for the base and the head named on the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=Path.cwd())
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--out", type=Path, required=True)
    asked = parser.parse_args()
    try:
        install_test_dependencies(asked.checkout, asked.base, asked.head, asked.out)
    except (InstallFailed, OSError) as error:
        # An OSError is Docker that cannot be started, or a folder that is there already.
        print(f"the dependencies were not installed: {error}", file=sys.stderr)
        return 1
    return 0
