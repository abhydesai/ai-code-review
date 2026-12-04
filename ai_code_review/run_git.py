"""Runs one git command in a checkout."""

import subprocess
from pathlib import Path


def run_git(
    checkout: Path, *arguments: str, environment: dict[str, str] | None = None
) -> tuple[bool, str]:
    """Run git in the checkout and return whether it failed, and what it printed."""
    result = subprocess.run(
        ["git", "-C", str(checkout), "-c", "core.quotePath=false", *arguments],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        env=environment,
    )
    return result.returncode != 0, result.stdout


def files_at(checkout: Path, commit: str) -> list[str]:
    """Return the path of every file the commit holds, however unusual its name.

    Git puts an unusual name in quotes unless the names are separated by NUL, and reading
    them as text would turn a carriage return in a name into a newline.
    """
    listed = subprocess.run(
        ["git", "-C", str(checkout), "ls-tree", "-r", "-z", "--name-only", commit],
        capture_output=True,
        check=False,
    ).stdout
    return [name.decode("utf-8", "replace") for name in listed.split(b"\0") if name]


def commit_id(checkout: Path, name: str) -> str:
    """Return the full id of the commit the name stands for, or nothing if none."""
    failed, found = run_git(
        checkout, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}"
    )
    return "" if failed else found.strip()


def is_commit(checkout: Path, commit: str) -> bool:
    """Say whether the name is a commit in the checkout."""
    failed, _ = run_git(
        checkout, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}"
    )
    return not failed


def is_file_at(checkout: Path, commit: str, path: str) -> bool:
    """Say whether the commit has a file, not a folder, at the path."""
    found = run_git(checkout, "cat-file", "-t", f"{commit}:{path}")[1]
    return bool(path) and found.strip() == "blob"


def is_ancestor(checkout: Path, earlier: str, later: str) -> bool:
    """Say whether the later commit was built on the earlier one, or is the same."""
    return not run_git(checkout, "merge-base", "--is-ancestor", earlier, later)[0]
