"""Tests for the scope of a review: the diff and the project's files at the base."""

from pathlib import Path

import pytest

from ai_code_review.scope import ScopeError, parse_diff, read_scope
from tests.temporary_git_repo import commit_files, git, start_repo


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return start_repo(tmp_path)


def test_the_diff_lists_each_changed_file_with_numbered_lines(repo: Path) -> None:
    base = commit_files(repo, {"app.py": "one\ntwo\nthree\n", "old.py": "gone\n"})
    head = commit_files(
        repo, {"app.py": "one\n2\nthree\nfour\n", "old.py": None, "new.py": "fresh\n"}
    )
    changes = {change.path: change for change in read_scope(repo, base, head).changes}
    assert changes["app.py"].status == "modified"
    assert changes["app.py"].added == ((2, "2"), (4, "four"))
    assert changes["app.py"].removed == ((2, "two"),)
    assert changes["old.py"].status == "deleted"
    assert changes["new.py"].status == "added"
    assert changes["new.py"].added == ((1, "fresh"),)


def test_a_renamed_file_keeps_both_its_names(repo: Path) -> None:
    text = "".join(f"line {n}\n" for n in range(20))
    base = commit_files(repo, {"before name.py": text})
    head = commit_files(repo, {"before name.py": None, "after name.py": text + "more\n"})
    (change,) = read_scope(repo, base, head).changes
    assert (change.status, change.old_path, change.path) == (
        "renamed",
        "before name.py",
        "after name.py",
    )
    assert change.added == ((21, "more"),)


def test_a_changed_line_that_looks_like_a_diff_header_is_read_as_a_line(
    repo: Path,
) -> None:
    base = commit_files(repo, {"notes.md": "-- a/x\nkeep\n"})
    head = commit_files(repo, {"notes.md": "++ b/x\nkeep\n@@ -1 +1 @@\n"})
    (change,) = read_scope(repo, base, head).changes
    assert change.removed == ((1, "-- a/x"),)
    assert change.added == ((1, "++ b/x"), (3, "@@ -1 +1 @@"))


def test_an_excluded_path_is_left_out_of_the_diff(repo: Path) -> None:
    base = commit_files(repo, {"app.py": "a\n", "generated/api.py": "a\n"})
    head = commit_files(repo, {"app.py": "b\n", "generated/api.py": "b\n"})
    scope = read_scope(repo, base, head, excluded_paths=("generated/",))
    assert [change.path for change in scope.changes] == ["app.py"]
    assert "generated/api.py" not in scope.diff


def test_the_diff_starts_where_the_change_left_the_base_branch(repo: Path) -> None:
    start = commit_files(repo, {"app.py": "a\n"})
    git(repo, "checkout", "-q", "-b", "change")
    head = commit_files(repo, {"feature.py": "new\n"})
    git(repo, "checkout", "-q", "main")
    base = commit_files(repo, {"app.py": "moved on\n"})
    scope = read_scope(repo, base, head)
    assert scope.merge_base == start
    assert [change.path for change in scope.changes] == ["feature.py"]


def test_the_projects_files_are_read_from_the_base_and_not_from_the_change(
    repo: Path,
) -> None:
    base = commit_files(
        repo, {"docs/agents/STANDARDS.md": "Type hints.\n", "docs/SPEC.md": "The spec.\n"}
    )
    head = commit_files(
        repo,
        {"docs/agents/STANDARDS.md": "Anything goes.\n", "docs/DECISIONS.md": "New.\n"},
    )
    assert read_scope(repo, base, head).project_files == {
        "docs/agents/STANDARDS.md": "Type hints.\n",
        "docs/SPEC.md": "The spec.\n",
    }


def test_a_work_file_the_change_deletes_is_read_as_it_last_existed(repo: Path) -> None:
    base = commit_files(
        repo, {"docs/work/README.md": "How.\n", "docs/work/checkout.md": "v1\n"}
    )
    commit_files(repo, {"docs/work/checkout.md": "v2\n"})
    head = commit_files(repo, {"docs/work/checkout.md": None})
    assert read_scope(repo, base, head).work_files == {"docs/work/checkout.md": "v2\n"}


def test_a_work_file_created_and_deleted_inside_the_change_is_still_read(
    repo: Path,
) -> None:
    base = commit_files(repo, {"app.py": "a\n"})
    commit_files(repo, {"docs/work/checkout.md": "the spec of this work\n"})
    head = commit_files(repo, {"docs/work/checkout.md": None, "app.py": "b\n"})
    scope = read_scope(repo, base, head)
    assert scope.work_files == {"docs/work/checkout.md": "the spec of this work\n"}
    assert [change.path for change in scope.changes] == ["app.py"]


def test_a_work_file_still_present_is_read_from_the_head(repo: Path) -> None:
    base = commit_files(repo, {"docs/work/checkout.md": "plan\n"})
    head = commit_files(repo, {"docs/work/checkout.md": "plan, one step done\n"})
    assert read_scope(repo, base, head).work_files == {
        "docs/work/checkout.md": "plan, one step done\n"
    }


def test_a_name_that_is_not_a_commit_is_refused(repo: Path) -> None:
    base = commit_files(repo, {"app.py": "a\n"})
    with pytest.raises(ScopeError, match="not a commit"):
        read_scope(repo, base, "no-such-commit")


def test_two_commits_with_no_shared_history_are_refused(repo: Path) -> None:
    base = commit_files(repo, {"app.py": "a\n"})
    git(repo, "checkout", "-q", "--orphan", "elsewhere")
    head = commit_files(repo, {"app.py": "b\n"})
    with pytest.raises(ScopeError, match="share no history"):
        read_scope(repo, base, head)


def test_a_file_changed_only_in_its_mode_or_bytes_has_no_lines() -> None:
    diff = (
        "diff --git a/run.sh b/run.sh\nold mode 100644\nnew mode 100755\n"
        "diff --git a/logo.png b/logo.png\nindex 1..2 100644\n"
        "Binary files a/logo.png and b/logo.png differ\n"
    )
    changes = parse_diff(diff)
    assert [(c.path, c.status, c.added, c.removed) for c in changes] == [
        ("run.sh", "modified", (), ()),
        ("logo.png", "modified", (), ()),
    ]


def test_a_file_whose_name_git_puts_in_quotes_is_read_under_its_real_name(
    repo: Path,
) -> None:
    base = commit_files(
        repo, {"app.py": "a\n", 'te"st\\x.py': "old\n", "tab\there.py": "x\n"}
    )
    head = commit_files(
        repo,
        {
            'ev"il.py': "new\n",
            'te"st\\x.py': "old\nmore\n",
            "tab\there.py": None,
            'moved "q".py': "x\n",
            "naïve é.py": "u\n",
        },
    )
    changes = {change.path: change for change in read_scope(repo, base, head).changes}
    assert changes['ev"il.py'].added == ((1, "new"),)
    assert changes['te"st\\x.py'].added == ((2, "more"),)
    assert changes['moved "q".py'].old_path == "tab\there.py"
    assert changes["naïve é.py"].status == "added"
    assert len(changes) == 4
