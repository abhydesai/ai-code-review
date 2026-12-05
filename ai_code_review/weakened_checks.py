"""Flags, without a model, weakened checks and changed check settings."""

import json
import re
import tomllib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

from ai_code_review.run_git import files_at, run_git
from ai_code_review.scope import FileChange

# One tool's settings: the files that hold nothing else, where a change is flagged, and
# the table that holds the same tool's settings in a file with other things in it.
Tool = tuple[tuple[str, ...], str]
TOOLS: tuple[Tool, ...] = (
    (("ruff.toml", ".ruff.toml"), "tool.ruff"),
    ((".coveragerc",), "tool.coverage"),
    (("pytest.ini",), "tool.pytest"),
    (("eslint.config.*", ".eslintrc*", ".eslintignore"), "eslintConfig"),
    ((".prettierrc*", "prettier.config.*", ".prettierignore"), "prettier"),
    (("vitest.config.*",), ""),
    # The scripts of a `package.json` in a folder take over from those of one above it.
    ((), "scripts"),
)
# Files in another format that can hold a tool's settings, and how its sections start.
INI_FILES = ("setup.cfg", "tox.ini")
INI_SECTIONS = {
    "tool.pytest": ("[tool:pytest]", "[pytest]"),
    "tool.coverage": ("[coverage:",),
}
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
    """One edit that weakens a check or may weaken one: where it is and what it does.

    Only an added skip blocks. A changed setting does not: the comparison cannot tell
    a looser check from a stricter one. A removed test does not: the count cannot tell
    a test that was replaced from one that was dropped.
    """

    path: str
    line: int
    anchor: str
    what: str
    blocks: bool = True


def find_weakened_checks(
    checkout: Path, merge_base: str, head_commit: str, changes: Sequence[FileChange]
) -> tuple[WeakenedCheck, ...]:
    """Return changed check settings, added skips and deleted tests."""
    found = []
    for change in changes:
        found += _changed_settings(checkout, merge_base, head_commit, change)
        found += _added_skips(change)
    return (*found, *_deleted_tests(changes))


def _changed_settings(
    checkout: Path, merge_base: str, head_commit: str, change: FileChange
) -> list[WeakenedCheck]:
    """Flag a changed settings file, or a changed settings table in a shared file.

    Settings added where the base had none for that tool are not flagged: there was no
    check to weaken. A new file that takes over from settings the base has is flagged.
    """
    path = PurePosixPath(change.path)

    def base_has_settings(tool: Tool | None) -> bool:
        return tool is not None and _base_has_settings_for(
            checkout, merge_base, tool, path.parent
        )

    own = next((tool for tool in TOOLS if _matches(path.name, tool[0])), None)
    if own:
        if change.status != "added":
            what = f"changes the settings file {change.path}"
        elif base_has_settings(own):
            what = f"adds the settings file {change.path} over settings the base has"
        else:
            return []
        return [WeakenedCheck(change.path, 0, path.name, what, blocks=False)]
    if path.name not in SETTINGS_TABLES:
        return []
    before = _tables(checkout, f"{merge_base}:{change.old_path}", path.name)
    after = _tables(checkout, f"{head_commit}:{change.path}", path.name)
    found = []
    for table in SETTINGS_TABLES[path.name]:
        if before.get(table) == after.get(table):
            continue
        of_tool = next((tool for tool in TOOLS if tool[1] == table), None)
        if before.get(table) is None and not base_has_settings(of_tool):
            continue
        what = f"changes the settings under {table}"
        found.append(WeakenedCheck(change.path, 0, table, what, blocks=False))
    return found


def _matches(name: str, patterns: tuple[str, ...]) -> bool:
    """Say whether the file name fits one of the patterns."""
    return any(fnmatch(name, pattern) for pattern in patterns)


def _base_has_settings_for(
    checkout: Path, merge_base: str, tool: Tool, folder: PurePosixPath
) -> bool:
    """Say whether the base holds the tool's settings in the folder or one above it.

    Those are the settings a new file or table in the folder would take over from.

    This handles the common cases: the usual places a tool keeps its settings, and
    ordinary file names. It is not meant to cover every way the lookup can miss, and it
    is not tested against someone trying to get past it. A file name that is not valid
    UTF-8 is one known miss.
    """
    files, table = tool
    for path in map(PurePosixPath, files_at(checkout, merge_base)):
        if not folder.is_relative_to(path.parent):
            continue
        if _matches(path.name, files):
            return True
        if path.name in SETTINGS_TABLES:
            tables = _tables(checkout, f"{merge_base}:{path}", path.name)
            if tables.get(table) is not None:
                return True
        if path.name in INI_FILES and table in INI_SECTIONS:
            text = run_git(checkout, "show", f"{merge_base}:{path}")[1]
            # At the start of a line, so that a comment naming a section is not one.
            sections = "|".join(map(re.escape, INI_SECTIONS[table]))
            if re.search(rf"^\s*(?:{sections})", text, re.MULTILINE):
                return True
    return False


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
            found.append(
                WeakenedCheck(change.path, 0, change.old_path, what, blocks=False)
            )
        elif change.status == "deleted" and (gone or not removed):
            what = f"deletes the test file {change.path}"
            found.append(WeakenedCheck(change.path, 0, change.path, what, blocks=False))
        elif change.status != "deleted" and len(gone) > len(new):
            names = ", ".join(name for name, _ in gone)
            what = f"removes {len(gone)} tests and adds {len(new)}: {names}"
            anchor = gone[0][1].strip()
            found.append(WeakenedCheck(change.path, 0, anchor, what, blocks=False))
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
