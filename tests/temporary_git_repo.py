"""Builds a small git repo in a temporary folder for a test."""

import subprocess
from pathlib import Path


def git(repo: Path, *arguments: str) -> str:
    """Run git in the repo, free of the machine's own git settings and hooks."""
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
    quiet = ["-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
    command = ["git", "-C", str(repo), *identity, *quiet, *arguments]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


def start_repo(folder: Path) -> Path:
    """Make the folder an empty git repo on the branch `main`."""
    git(folder, "init", "-q", "-b", "main")
    return folder


def commit_files(repo: Path, files: dict[str, str | None]) -> str:
    """Write the files (None deletes one), commit, and return the commit."""
    for name, text in files.items():
        path = repo / name
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", "a change")
    return git(repo, "rev-parse", "HEAD").strip()
