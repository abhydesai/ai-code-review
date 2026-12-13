"""Keeps a copy of each review's findings file and answers in a folder a person names."""

import shutil
from datetime import UTC, datetime
from pathlib import Path

from ai_code_review.models import ModelError, read_environment_value
from ai_code_review.run_git import run_git

RECORDS_VARIABLE = "AI_CODE_REVIEW_RECORDS_DIR"


class RecordsError(ValueError):
    """The records folder cannot be used."""


def records_folder() -> Path | None:
    """Return the folder the variable names, or None when it is not set."""
    try:
        named = read_environment_value(RECORDS_VARIABLE)
    except ModelError as error:
        raise RecordsError(str(error)) from error
    return Path(named).expanduser().resolve() if named else None


def check_records_folder(folder: Path) -> None:
    """Refuse a folder whose files git would offer to commit.

    The records must stay out of every repo's history, so a folder inside a git work
    tree has to be one git ignores there. This asks git about the folder itself. It
    does not look for files inside it that were committed before it was ignored.
    """
    # The folder may not exist yet, and git can only be run in one that does.
    existing = folder
    while not existing.is_dir() and existing != existing.parent:
        existing = existing.parent
    not_in_a_work_tree, inside = run_git(existing, "rev-parse", "--is-inside-work-tree")
    if not_in_a_work_tree or inside.strip() != "true":
        return
    # The slash makes git match the patterns that only fit a folder, such as `records/`.
    not_ignored, _ = run_git(existing, "check-ignore", "--quiet", f"{folder}/")
    if not_ignored:
        repo = run_git(existing, "rev-parse", "--show-toplevel")[1].strip()
        raise RecordsError(
            f"{RECORDS_VARIABLE} names {folder}, which is inside the git repo {repo} "
            "and is not ignored there. Name a folder outside a repo, or add it to "
            "that repo's .gitignore."
        )


def save_record(
    records: Path,
    checkout: Path,
    commit: str,
    findings_file: Path,
    answers_folder: Path,
    pull_request: int | None = None,
    now: datetime | None = None,
) -> Path:
    """Copy the findings file and the answers folder under the project and the change.

    The commit is the one the review reviewed, as its findings file names it. Returns
    the copy of the findings file, `<project>/<change>/<time>-<commit>.json`, with
    `-pr<number>` before the suffix when the pull request is given. A second record
    under the same name gets `-2` after the commit.
    """
    folder = records / checkout.resolve().name / _change(checkout, commit)
    folder.mkdir(parents=True, exist_ok=True)
    time = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    number = f"-pr{pull_request}" if pull_request is not None else ""
    copy, count = folder / f"{time}-{commit[:12]}{number}.json", 1
    while copy.exists():
        count += 1
        copy = folder / f"{time}-{commit[:12]}-{count}{number}.json"
    shutil.copy(findings_file, copy)
    if answers_folder.is_dir():
        shutil.copytree(answers_folder, copy.with_suffix(".answers"))
    return copy


def _change(checkout: Path, commit: str) -> str:
    """Name the change by a branch at the commit, the checked out one first."""
    current = run_git(checkout, "branch", "--show-current")[1].strip()
    # `git branch --points-at` also lists a detached checkout, which is not a branch.
    listed = run_git(
        checkout,
        "for-each-ref",
        "--points-at",
        commit,
        "--format=%(refname:short)",
        "refs/heads",
    )[1]
    branches = [line for line in listed.splitlines() if line]
    if current in branches:
        return _as_folder_name(current)
    return _as_folder_name(branches[0]) if branches else commit[:12]


def _as_folder_name(branch: str) -> str:
    return branch.replace("/", "_")
