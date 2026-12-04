"""Computes the diff of a change and reads the project's rules from the base commit."""

import re
from dataclasses import dataclass
from pathlib import Path

from ai_code_review.run_git import is_commit, run_git

PROJECT_FILES = (
    "docs/agents/STANDARDS.md",
    "docs/SPEC.md",
    "docs/DECISIONS.md",
    "docs/agents/AREAS.md",
)
WORK_FOLDER = "docs/work/"
WORK_README = "docs/work/README.md"

_FILE_HEADER = "diff --git "
_QUOTED_BYTE = re.compile(rb"\\([0-7]{3}|.)", re.DOTALL)
_QUOTED_LETTERS = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13}
_HUNK_HEADER = re.compile(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


class ScopeError(ValueError):
    """A change whose scope cannot be computed, with the reason."""


@dataclass(frozen=True)
class FileChange:
    """What the change does to one file: its added and removed lines, each numbered."""

    path: str
    old_path: str
    status: str
    added: tuple[tuple[int, str], ...]
    removed: tuple[tuple[int, str], ...]
    # For each removed line, the number of the head line now in its place.
    removed_before: tuple[int, ...] = ()


@dataclass(frozen=True)
class Scope:
    """What a review reads: the diff, and the project's files the change cannot edit."""

    merge_base: str
    head_commit: str
    diff: str
    changes: tuple[FileChange, ...]
    project_files: dict[str, str]
    work_files: dict[str, str]


def read_scope(
    checkout: Path,
    base_commit: str,
    head_commit: str,
    excluded_paths: tuple[str, ...] = (),
) -> Scope:
    """Return the change since it left the base, and the project's files at the base."""
    for commit in (base_commit, head_commit):
        if not is_commit(checkout, commit):
            raise ScopeError(f"{commit} is not a commit in {checkout}")
    failed, found = run_git(checkout, "merge-base", base_commit, head_commit)
    if failed:
        raise ScopeError(f"{base_commit} and {head_commit} share no history")
    merge_base = found.strip()
    diff = diff_between(checkout, merge_base, head_commit, excluded_paths)
    project_files = {}
    for path in PROJECT_FILES:
        missing, text = run_git(checkout, "show", f"{base_commit}:{path}")
        if not missing:
            project_files[path] = text
    return Scope(
        merge_base=merge_base,
        head_commit=head_commit,
        diff=diff,
        changes=parse_diff(diff),
        project_files=project_files,
        work_files=_work_files(checkout, merge_base, head_commit),
    )


def parse_diff(diff: str) -> tuple[FileChange, ...]:
    """Split a git diff into its files, with the added and removed lines of each."""
    blocks: list[list[str]] = []
    for line in diff.split("\n"):
        if line.startswith(_FILE_HEADER):
            blocks.append([line])
        elif blocks:
            blocks[-1].append(line)
    return tuple(_parse_file(block) for block in blocks)


def diff_between(
    checkout: Path, old: str, new: str, excluded_paths: tuple[str, ...] = ()
) -> str:
    """Return the diff between two commits in the one form `parse_diff` reads."""
    form = ["--no-color", "--no-ext-diff", "-M", "--src-prefix=a/", "--dst-prefix=b/"]
    excluded = [f":(exclude){path}" for path in excluded_paths]
    failed, diff = run_git(checkout, "diff", *form, old, new, "--", ".", *excluded)
    if failed:
        raise ScopeError(f"git could not compute the diff from {old} to {new}")
    return diff


def _parse_file(block: list[str]) -> FileChange:
    """Read one file's part of a diff."""
    path = old_path = _path_in_header(block[0])
    status = "modified"
    first_hunk = next((i for i, line in enumerate(block) if line.startswith("@@")), None)
    for line in block[1:first_hunk]:
        if line.startswith("new file mode"):
            status = "added"
        elif line.startswith("deleted file mode"):
            status = "deleted"
        elif line.startswith("rename from "):
            status, old_path = "renamed", _unquoted(line[len("rename from ") :])
        elif line.startswith("rename to "):
            path = _unquoted(line[len("rename to ") :])
    added, removed, removed_before = _hunk_lines(block[first_hunk:] if first_hunk else [])
    return FileChange(path, old_path, status, added, removed, removed_before)


def _path_in_header(header: str) -> str:
    """Return the path in `diff --git a/<path> b/<path>`, where no rename is involved.

    Git puts a path in quotes when it holds a quote, a backslash or a control
    character. A renamed file's two paths are read from its `rename` lines instead.
    """
    both = header[len(_FILE_HEADER) :]
    if both.startswith('"'):
        end = next(
            i
            for i in range(1, len(both))
            if both[i] == '"' and _backslashes(both, i) % 2 == 0
        )
        return _unquoted(both[: end + 1]).removeprefix("a/")
    return both[len("a/") : (len(both) - len(" b/")) // 2 + 1]


def _backslashes(text: str, end: int) -> int:
    """Count the backslashes just before a position."""
    return len(text[:end]) - len(text[:end].rstrip("\\"))


def _unquoted(path: str) -> str:
    """Return a path as it is, from the quoted form git prints for an unusual one."""
    if not path.startswith('"'):
        return path

    def byte(escape: re.Match[bytes]) -> bytes:
        code = escape[1].decode()
        if len(code) == 3:
            return bytes([int(code, 8)])
        return bytes([_QUOTED_LETTERS.get(code, ord(code))])

    return _QUOTED_BYTE.sub(byte, path[1:-1].encode()).decode("utf-8", "replace")


def _hunk_lines(
    lines: list[str],
) -> tuple[tuple[tuple[int, str], ...], tuple[tuple[int, str], ...], tuple[int, ...]]:
    """Number the added lines as they are at head and the removed ones as at the base."""
    added, removed, removed_before = [], [], []
    old_number = new_number = 0
    for line in lines:
        header = _HUNK_HEADER.match(line)
        if header:
            old_number, new_number = int(header[1]), int(header[2])
        elif line.startswith("+"):
            added.append((new_number, line[1:]))
            new_number += 1
        elif line.startswith("-"):
            removed.append((old_number, line[1:]))
            removed_before.append(new_number)
            old_number += 1
        elif not line.startswith("\\"):
            old_number += 1
            new_number += 1
    return tuple(added), tuple(removed), tuple(removed_before)


def _work_files(checkout: Path, merge_base: str, head_commit: str) -> dict[str, str]:
    """Return each work file as it last existed: at head, or just before its deletion."""
    files = {}
    _, at_head = run_git(
        checkout, "ls-tree", "-r", "--name-only", head_commit, "--", WORK_FOLDER
    )
    for path in at_head.splitlines():
        if path != WORK_README:
            files[path] = run_git(checkout, "show", f"{head_commit}:{path}")[1]
    # The log is newest first, so the first deletion seen for a path is its last.
    _, deletions = run_git(
        checkout,
        "log",
        "--diff-filter=D",
        "--name-only",
        "--format=commit %H",
        f"{merge_base}..{head_commit}",
        "--",
        WORK_FOLDER,
    )
    commit = ""
    for line in deletions.splitlines():
        if line.startswith("commit "):
            commit = line[len("commit ") :]
        elif line and line != WORK_README and line not in files:
            files[line] = run_git(checkout, "show", f"{commit}^:{line}")[1]
    return files
