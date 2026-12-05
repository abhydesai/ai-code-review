"""Tests for flagging edits that weaken a project's checks."""

from pathlib import Path

import pytest

from ai_code_review.scope import read_scope
from ai_code_review.weakened_checks import WeakenedCheck, find_weakened_checks
from tests.temporary_git_repo import commit_files, start_repo

PYPROJECT = (
    '[project]\nname = "app"\ndependencies = []\n\n'
    "[tool.ruff]\nline-length = 90\n\n"
    '[tool.pytest.ini_options]\naddopts = "--cov-fail-under=80"\n'
)
TESTS = (
    "def test_adds():\n    assert add(1, 2) == 3\n\n\n"
    "def test_subtracts():\n    assert subtract(3, 2) == 1\n"
)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return start_repo(tmp_path)


def _weakened(
    repo: Path, before: dict[str, str | None], after: dict[str, str | None]
) -> tuple[WeakenedCheck, ...]:
    """Commit the files before and after a change and return what the change weakens."""
    base = commit_files(repo, before)
    head = commit_files(repo, after)
    scope = read_scope(repo, base, head)
    return find_weakened_checks(repo, scope.merge_base, head, scope.changes)


def test_a_lowered_coverage_threshold_in_pyproject_is_flagged(repo: Path) -> None:
    lowered = PYPROJECT.replace("fail-under=80", "fail-under=40")
    (found,) = _weakened(repo, {"pyproject.toml": PYPROJECT}, {"pyproject.toml": lowered})
    assert (found.path, found.anchor) == ("pyproject.toml", "tool.pytest")
    assert not found.blocks


def test_a_pyproject_change_outside_lint_and_coverage_is_not_flagged(repo: Path) -> None:
    with_dependency = PYPROJECT.replace("dependencies = []", 'dependencies = ["httpx"]')
    after: dict[str, str | None] = {"pyproject.toml": with_dependency}
    assert _weakened(repo, {"pyproject.toml": PYPROJECT}, after) == ()


def test_a_pyproject_that_can_no_longer_be_read_is_flagged(repo: Path) -> None:
    found = _weakened(
        repo, {"pyproject.toml": PYPROJECT}, {"pyproject.toml": "[tool.ruff\n"}
    )
    assert {check.anchor for check in found} == {"tool.ruff", "tool.pytest"}


def test_a_changed_script_in_package_json_is_flagged_and_a_dependency_is_not(
    repo: Path,
) -> None:
    before = '{"scripts": {"lint": "eslint ."}, "dependencies": {"react": "19.0.0"}}'
    bumped = before.replace("19.0.0", "19.1.0")
    assert _weakened(repo, {"package.json": before}, {"package.json": bumped}) == ()
    softened = bumped.replace("eslint .", "eslint . || true")
    (found,) = _weakened(repo, {"package.json": bumped}, {"package.json": softened})
    assert found.anchor == "scripts"


def test_settings_added_where_the_base_had_none_are_not_flagged(repo: Path) -> None:
    package = '{"scripts": {"lint": "eslint ."}}'
    after: dict[str, str | None] = {
        "pyproject.toml": PYPROJECT,
        "package.json": package,
        "ruff.toml": "line-length = 90\n",
    }
    assert _weakened(repo, {"app.py": "a\n"}, after) == ()


def test_a_settings_table_added_to_a_file_that_had_none_is_not_flagged(
    repo: Path,
) -> None:
    without_ruff = PYPROJECT.replace("[tool.ruff]\nline-length = 90\n\n", "")
    assert (
        _weakened(repo, {"pyproject.toml": without_ruff}, {"pyproject.toml": PYPROJECT})
        == ()
    )


@pytest.mark.parametrize(
    "new_file", ["pytest.ini", "ruff.toml", "tests/pytest.ini", "app/pyproject.toml"]
)
def test_new_settings_are_flagged_when_they_take_over_from_settings_the_base_has(
    repo: Path, new_file: str
) -> None:
    text = PYPROJECT if new_file.endswith("pyproject.toml") else ""
    (found, *_) = _weakened(repo, {"pyproject.toml": PYPROJECT}, {new_file: text})
    assert found.path == new_file


@pytest.mark.parametrize(
    ("before", "new_file", "text"),
    [
        ({"setup.cfg": "[tool:pytest]\naddopts = -x\n"}, "pytest.ini", "[pytest]\n"),
        ({"tox.ini": "[coverage:report]\nfail_under = 80\n"}, ".coveragerc", ""),
        ({"package.json": '{"scripts": {"lint": "eslint ."}}'}, "app/package.json", "{}"),
        ({'odd "q"/pyproject.toml': PYPROJECT}, 'odd "q"/pytest.ini', ""),
        ({"odd\rname/pyproject.toml": PYPROJECT}, "odd\rname/pytest.ini", ""),
        ({"ruff.toml": "line-length = 90\n"}, "app/ruff.toml", ""),
        ({"eslint.config.mjs": "export default [];\n"}, ".eslintignore", "dist\n"),
    ],
)
def test_new_settings_are_flagged_whichever_file_holds_the_base_s_settings(
    repo: Path, before: dict[str, str | None], new_file: str, text: str
) -> None:
    if new_file.endswith("package.json"):
        text = '{"scripts": {"lint": "eslint . || true"}}'
    (found,) = _weakened(repo, before, {new_file: text})
    assert found.path == new_file


def test_a_comment_that_names_a_section_is_not_settings_the_base_has(repo: Path) -> None:
    before: dict[str, str | None] = {"setup.cfg": "# pytest reads [tool:pytest] here\n"}
    assert _weakened(repo, before, {"pytest.ini": "[pytest]\n"}) == ()


def test_new_settings_are_not_flagged_when_only_another_folder_has_that_tool_s_settings(
    repo: Path,
) -> None:
    before: dict[str, str | None] = {"backend/pyproject.toml": PYPROJECT}
    after: dict[str, str | None] = {
        "frontend/ruff.toml": "line-length = 90\n",
        "frontend/pyproject.toml": PYPROJECT,
    }
    assert _weakened(repo, before, after) == ()


def test_a_removed_settings_table_is_flagged(repo: Path) -> None:
    without_ruff = PYPROJECT.replace("[tool.ruff]\nline-length = 90\n\n", "")
    (found,) = _weakened(
        repo, {"pyproject.toml": PYPROJECT}, {"pyproject.toml": without_ruff}
    )
    assert found.anchor == "tool.ruff"


def test_a_deleted_settings_file_is_flagged(repo: Path) -> None:
    (found,) = _weakened(repo, {"ruff.toml": "line-length = 90\n"}, {"ruff.toml": None})
    assert found.path == "ruff.toml"


@pytest.mark.parametrize(
    "name", ["ruff.toml", "frontend/eslint.config.mjs", ".coveragerc", "vitest.config.ts"]
)
def test_any_change_to_a_lint_or_coverage_settings_file_is_flagged(
    repo: Path, name: str
) -> None:
    (found,) = _weakened(repo, {name: "strict\n"}, {name: "loose\n"})
    assert found.path == name
    assert "settings file" in found.what
    assert not found.blocks


@pytest.mark.parametrize(
    ("name", "line"),
    [
        ("tests/test_app.py", "@pytest.mark.skip(reason='flaky')"),
        ("tests/test_app.py", "@pytest.mark.xfail"),
        ("app.py", "import os, sys  # noqa: E401"),
        ("app.py", "value = load()  # type: ignore[no-any-return]"),
        ("app.py", "def debug():  # pragma: no cover"),
        ("src/app.test.ts", "it.skip('adds', () => {})"),
        ("src/app.ts", "// eslint-disable-next-line no-console"),
        ("src/app.ts", "// @ts-ignore"),
    ],
)
def test_an_added_skip_is_flagged_at_its_line(repo: Path, name: str, line: str) -> None:
    (found,) = _weakened(repo, {name: "first\n"}, {name: f"first\n{line}\n"})
    assert (found.path, found.line, found.anchor) == (name, 2, line)
    assert found.blocks


def test_a_skip_that_was_only_moved_or_reindented_is_not_flagged(repo: Path) -> None:
    before = "import os, sys  # noqa: E401\n\nprint(1)\n"
    after = "print(1)\n\nif True:\n    import os, sys  # noqa: E401\n"
    assert _weakened(repo, {"app.py": before}, {"app.py": after}) == ()


def test_a_skip_marker_in_a_file_that_is_not_code_is_not_flagged(repo: Path) -> None:
    after: dict[str, str | None] = {"README.md": "Mark it with `# noqa`.\n"}
    assert _weakened(repo, {"README.md": "Notes.\n"}, after) == ()


def test_a_deleted_test_file_is_flagged(repo: Path) -> None:
    (found,) = _weakened(
        repo, {"tests/test_app.py": TESTS, "app.py": "a\n"}, {"tests/test_app.py": None}
    )
    assert "deletes the test file" in found.what
    assert not found.blocks


def test_a_test_removed_from_a_file_is_flagged_by_name(repo: Path) -> None:
    kept = TESTS.split("\n\n\n")[0] + "\n"
    (found,) = _weakened(repo, {"tests/test_app.py": TESTS}, {"tests/test_app.py": kept})
    assert "test_subtracts" in found.what
    assert found.anchor == "def test_subtracts():"
    assert not found.blocks


def test_a_renamed_test_is_not_flagged(repo: Path) -> None:
    renamed = TESTS.replace("test_subtracts", "test_three_minus_two_is_one")
    after: dict[str, str | None] = {"tests/test_app.py": renamed}
    assert _weakened(repo, {"tests/test_app.py": TESTS}, after) == ()


def test_a_test_moved_to_another_file_is_not_flagged(repo: Path) -> None:
    first, second = TESTS.split("\n\n\n")
    after: dict[str, str | None] = {
        "tests/test_app.py": first + "\n",
        "tests/test_subtract.py": second,
    }
    assert _weakened(repo, {"tests/test_app.py": TESTS}, after) == ()


def test_a_renamed_test_file_is_not_flagged(repo: Path) -> None:
    after: dict[str, str | None] = {
        "tests/test_app.py": None,
        "tests/test_sums.py": TESTS,
    }
    assert _weakened(repo, {"tests/test_app.py": TESTS}, after) == ()


def test_a_removed_vitest_test_is_flagged(repo: Path) -> None:
    before = "it('adds', () => {\n  expect(add(1, 2)).toBe(3)\n})\n"
    after = "// nothing left\n"
    (found,) = _weakened(repo, {"src/app.test.ts": before}, {"src/app.test.ts": after})
    assert "adds" in found.what


def test_a_change_that_weakens_nothing_is_not_flagged(repo: Path) -> None:
    more = TESTS + "\n\ndef test_multiplies():\n    assert multiply(2, 3) == 6\n"
    before: dict[str, str | None] = {"tests/test_app.py": TESTS, "app.py": "a\n"}
    after: dict[str, str | None] = {"tests/test_app.py": more, "app.py": "b\n"}
    assert _weakened(repo, before, after) == ()


def test_a_test_file_renamed_so_that_it_is_no_longer_run_is_flagged(repo: Path) -> None:
    after: dict[str, str | None] = {
        "tests/test_app.py": None,
        "tests/helper_app.py": TESTS,
    }
    (found,) = _weakened(repo, {"tests/test_app.py": TESTS}, after)
    assert "no longer run" in found.what
    assert not found.blocks
