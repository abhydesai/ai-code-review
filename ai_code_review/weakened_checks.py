"""Flags, without a model, edits that weaken a project's checks."""

import json
import re
import tomllib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

from ai_code_review.run_git import run_git
from ai_code_review.scope import FileChange

# Files that hold nothing but lint or coverage settings: any change to one is flagged.
SETTINGS_FILES = (
    "ruff.toml",
    ".ruff.toml",
    ".coveragerc",
    "pytest.ini",
    "eslint.config.*",
    ".eslintrc*",
    ".eslintignore",
    ".prettierrc*",
    "prettier.config.*",
    ".prettierignore",
    "vitest.config.*",
)
# Files that hold other things too: only a change under these tables is flagged.
SETTINGS_TABLES = {
    "pyproject.toml": ("tool.ruff", "tool.coverage", "tool.pytest"),
    "package.json": ("scripts", "eslintConfig", "prettier"),
}
JAVASCRIPT_SUFFIXES = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue")

_PYTHON_SKIP = re.compile(
    r"pytest\.mark\.(?:skip|skipif|xfail)\b|pytest\.skip\(|unittest\.skip"
    r"|#\s*noqa\b|#\s*type:\s*ignore|#\s*ty:\s*ignore|#\s*pragma:\s*no cover"
)
_JAVASCRIPT_SKIP = re.compile(
    r"\b(?:it|test|describe)\.(?:skip|todo)\b|\b(?:xit|xtest|xdescribe)\("
    r"|eslint-disable|@ts-ignore|@ts-expect-error|@ts-nocheck"
    r"|(?:istanbul|v8|c8) ignore"
)
_PYTHON_TEST = re.compile(r"^\s*(?:async\s+)?def\s+(test_\w+)\s*\(")
_JAVASCRIPT_TEST = re.compile(r"""^\s*(?:it|test)(?:\.\w+)*\(\s*(['"`])(.+?)\1""")


@dataclass(frozen=True)
class WeakenedCheck:
    """One edit that weakens a check: where it is and what it does."""

    path: str
    line: int
    anchor: str
    what: str


def find_weakened_checks(
    checkout: Path, merge_base: str, head_commit: str, changes: Sequence[FileChange]
) -> tuple[WeakenedCheck, ...]:
    """Return changed lint or coverage settings, added skips and deleted tests."""
    found = []
    for change in changes:
        found += _changed_settings(checkout, merge_base, head_commit, change)
        found += _added_skips(change)
    return (*found, *_deleted_tests(changes))


def _changed_settings(
    checkout: Path, merge_base: str, head_commit: str, change: FileChange
) -> list[WeakenedCheck]:
    """Flag a changed settings file, or a changed settings table in a shared file."""
    name = PurePosixPath(change.path).name
    if any(fnmatch(name, pattern) for pattern in SETTINGS_FILES):
        what = f"changes the settings file {change.path}"
        return [WeakenedCheck(change.path, 0, name, what)]
    if name not in SETTINGS_TABLES:
        return []
    before = _tables(checkout, f"{merge_base}:{change.old_path}", name)
    after = _tables(checkout, f"{head_commit}:{change.path}", name)
    return [
        WeakenedCheck(change.path, 0, table, f"changes the settings under {table}")
        for table in SETTINGS_TABLES[name]
        if before.get(table) != after.get(table)
    ]


def _tables(checkout: Path, file_at_commit: str, name: str) -> dict[str, object]:
    """Read the settings tables of a file at a commit; a file that is absent has none."""
    failed, text = run_git(checkout, "show", file_at_commit)
    if failed:
        return {}
    try:
        content = tomllib.loads(text) if name.endswith(".toml") else json.loads(text)
    except ValueError as error:
        return dict.fromkeys(SETTINGS_TABLES[name], f"cannot be read: {error}")
    tables = {}
    for table in SETTINGS_TABLES[name]:
        value = content
        for key in table.split("."):
            value = value.get(key) if isinstance(value, dict) else None
        tables[table] = value
    return tables


def _added_skips(change: FileChange) -> list[WeakenedCheck]:
    """Flag each added line that skips a test or silences a check."""
    if change.path.endswith(".py"):
        skip = _PYTHON_SKIP
    elif change.path.endswith(JAVASCRIPT_SUFFIXES):
        skip = _JAVASCRIPT_SKIP
    else:
        return []
    # A line that was only moved or reindented is removed as often as it is added.
    removed = Counter(text.strip() for _, text in change.removed)
    found = []
    for number, text in change.added:
        marker = skip.search(text)
        if not marker:
            continue
        if removed[text.strip()]:
            removed[text.strip()] -= 1
            continue
        found.append(
            WeakenedCheck(change.path, number, text.strip(), f"adds `{marker[0]}`")
        )
    return found


def _deleted_tests(changes: Sequence[FileChange]) -> list[WeakenedCheck]:
    """Flag a test file that loses more tests than it gains.

    A test that moves to another file, or is renamed, is not counted as deleted.
    """
    test_files = [change for change in changes if _is_test_file(change.old_path)]
    added_anywhere = {name for c in test_files for name, _ in _tests(c.path, c.added)}
    removed_anywhere = {n for c in test_files for n, _ in _tests(c.old_path, c.removed)}
    found = []
    for change in test_files:
        removed = _tests(change.old_path, change.removed)
        gone = [(name, text) for name, text in removed if name not in added_anywhere]
        new = {n for n, _ in _tests(change.path, change.added)} - removed_anywhere
        if change.status == "renamed" and not _is_test_file(change.path):
            what = f"renames the test file {change.old_path} so it is no longer run"
            found.append(WeakenedCheck(change.path, 0, change.old_path, what))
        elif change.status == "deleted" and (gone or not removed):
            what = f"deletes the test file {change.path}"
            found.append(WeakenedCheck(change.path, 0, change.path, what))
        elif change.status != "deleted" and len(gone) > len(new):
            names = ", ".join(name for name, _ in gone)
            what = f"removes {len(gone)} tests and adds {len(new)}: {names}"
            found.append(WeakenedCheck(change.path, 0, gone[0][1].strip(), what))
    return found


def _is_test_file(path: str) -> bool:
    """Say whether the path is a pytest or Vitest test file by its name."""
    name = PurePosixPath(path).name
    if name.endswith(".py"):
        return name.startswith("test_") or name.endswith("_test.py")
    return name.endswith(JAVASCRIPT_SUFFIXES) and (".test." in name or ".spec." in name)


def _tests(path: str, lines: Sequence[tuple[int, str]]) -> list[tuple[str, str]]:
    """Return the name and the line of each test defined on these lines."""
    found = []
    for _, text in lines:
        if path.endswith(".py"):
            match = _PYTHON_TEST.match(text)
            name = match[1] if match else ""
        else:
            match = _JAVASCRIPT_TEST.match(text)
            name = match[2] if match else ""
        if name:
            found.append((name, text))
    return found
