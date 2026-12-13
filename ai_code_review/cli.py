"""The `ai-code-review` command.

`run` reviews a change and `gate` decides pass or fail. `taken` and `stats` work on the
reviews `run` recorded.
"""

import argparse
import sys
from pathlib import Path

from ai_code_review import VERSION
from ai_code_review.findings import (
    FindingsError,
    FindingsFile,
    read_findings_file,
    write_findings_file,
)
from ai_code_review.gate import decide_gate
from ai_code_review.review_records import (
    RECORDS_VARIABLE,
    RecordsError,
    check_records_folder,
    project_name,
    read_records,
    records_folder,
    save_record,
)
from ai_code_review.review_stats import count_by_model, describe_stats
from ai_code_review.run_git import commit_id, is_ancestor
from ai_code_review.run_review import run_review
from ai_code_review.scope import ScopeError
from ai_code_review.settings import (
    SETTINGS_FILE,
    Settings,
    SettingsError,
    read_settings_file,
    settings_in_checkout,
)
from ai_code_review.taken_findings import TAKEN_FILE, read_taken, record_taken


def main(arguments: list[str] | None = None) -> int:
    """Run the command and return its exit code: 0 for done or pass, 1 otherwise."""
    parser = argparse.ArgumentParser(prog="ai-code-review", description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="review a change and write a findings file")
    run.add_argument("--base", required=True, help="the commit the change starts from")
    run.add_argument("--head", default="HEAD", help="the commit to review")
    run.add_argument("--out", type=Path, default=Path("findings.json"))
    run.add_argument(
        "--previous",
        type=Path,
        help="the findings file of the last review of this change; "
        "without it, the file at --out is used when it exists",
    )
    run.add_argument(
        "--pull-request",
        type=int,
        help="the pull request's number, kept with the review's record",
    )
    gate = commands.add_parser("gate", help="decide pass or fail from a findings file")
    gate.add_argument("--findings", type=Path, default=Path("findings.json"))
    gate.add_argument("--head", default="HEAD", help="the commit the gate is for")
    gate.add_argument(
        "--override-commit", default="", help="the commit a person lifted the cap for"
    )
    taken = commands.add_parser(
        "taken", help="record the findings that were taken into the code"
    )
    taken.add_argument("ids", nargs="+", metavar="finding-id")
    taken.add_argument(
        "--change", default="", help="the change, when several hold the finding"
    )
    stats = commands.add_parser(
        "stats", help="print what each model raised in each recorded review"
    )
    stats.add_argument("--project", default="", help="only this project's reviews")
    for command in (run, gate, taken):
        command.add_argument("--checkout", type=Path, default=Path("."))
    for command in (run, gate):
        command.add_argument(
            "--settings",
            type=Path,
            help=f"the settings file; without it, {SETTINGS_FILE} in the checkout",
        )
    given = parser.parse_args(arguments)
    commands_by_name = {"run": _run, "gate": _gate, "taken": _taken, "stats": _stats}
    try:
        return commands_by_name[given.command](given)
    except (FindingsError, RecordsError, ScopeError, SettingsError) as error:
        print(f"FAIL: {error}")
        return 1


def _run(given: argparse.Namespace) -> int:
    """Review the change, write the findings file and print the findings."""
    # Checked before the review, so a folder git would track stops it before a model
    # is paid.
    records = records_folder()
    if records:
        check_records_folder(records)
    previous = read_findings_file(given.previous) if given.previous else None
    if previous is None and given.out.exists():
        # The file may be left from another change, so it must lead to this commit.
        found = read_findings_file(given.out)
        if is_ancestor(given.checkout, found.head_commit, given.head):
            previous = found
        else:
            print(f"{given.out} is from another change and is not used.")
    answers_folder = given.out.with_suffix(".answers")
    file = run_review(
        given.checkout,
        given.base,
        given.head,
        previous,
        report=_progress,
        answers_folder=answers_folder,
        settings=_settings(given),
    )
    write_findings_file(file, given.out)
    print(describe_review(file))
    print(f"\nWritten to {given.out}. The reviewers' answers are in {answers_folder}.")
    if records:
        _record(records, given, file.head_commit, answers_folder)
    return 0 if file.completed else 1


def _record(
    records: Path, given: argparse.Namespace, commit: str, answers_folder: Path
) -> None:
    """Keep a copy of the review in the records folder, and say where or why not."""
    # The review is done and paid for, so a copy that fails is reported and the
    # review's result stands. This covers a folder or file that cannot be written,
    # not every way a copy can go wrong.
    try:
        copy = save_record(
            records,
            given.checkout,
            commit,
            given.out,
            answers_folder,
            given.pull_request,
        )
    except OSError as error:
        print(f"The review was not recorded in {records}: {error}", file=sys.stderr)
        return
    print(f"Recorded in {copy}.")


def _settings(given: argparse.Namespace) -> Settings:
    """The settings file named, or the checkout's own one as it is on disk."""
    if given.settings:
        return read_settings_file(given.settings, required=True)
    return settings_in_checkout(given.checkout)


def _progress(line: str) -> None:
    """Print a line of progress apart from the result, and at once."""
    print(line, file=sys.stderr, flush=True)


def _gate(given: argparse.Namespace) -> int:
    """Read the findings file, decide, and print the decision with its reasons."""
    file = read_findings_file(given.findings)
    if file.head_commit != commit_id(given.checkout, given.head):
        print(f"FAIL\n- {given.findings} is not a review of {given.head}")
        return 1
    result = decide_gate(file, _settings(given), given.override_commit)
    print("PASS" if result.passed else "FAIL")
    for reason in result.reasons:
        print(f"- {reason}")
    if result.warning:
        print(f"Warning: {result.warning}")
    return 0 if result.passed else 1


def _records_named() -> Path:
    """The records folder, refusing a command that needs it when none is named."""
    records = records_folder()
    if not records:
        raise RecordsError(f"{RECORDS_VARIABLE} is not set, so no review is recorded")
    check_records_folder(records)
    return records


def _taken(given: argparse.Namespace) -> int:
    """Record the findings as taken, in the change whose reviews hold them."""
    records, project = _records_named(), project_name(given.checkout)
    found, _ = read_records(records, project)
    by_change = record_taken(records, project, found, given.ids, given.change)
    for change, ids in by_change.items():
        print(f"Recorded as taken in {project}/{change}: {', '.join(ids)}")
    return 0


def _stats(given: argparse.Namespace) -> int:
    """Print each model's results in each recorded review."""
    records = _records_named()
    found, unread = read_records(records, given.project)
    taken = {
        place: read_taken(records.joinpath(*place, TAKEN_FILE))
        for place in {(record.project, record.change) for record in found}
    }
    print(describe_stats(count_by_model(found, taken)))
    for path in unread:
        print(f"Not read, as it is not a findings file: {path}", file=sys.stderr)
    return 0


def describe_review(file: FindingsFile) -> str:
    """Lay out a review for a person: its open findings, then how it ended."""
    lines = []
    for finding in file.findings:
        if finding.settled_at:
            continue
        lines += [
            f"{finding.kind}  {finding.path}:{finding.line}  {finding.title}",
            *(f"    {line}" for line in finding.body.splitlines()),
            f"    Raised by {', '.join(finding.raised_by)}.",
            "",
        ]
    settled = sum(1 for finding in file.findings if finding.settled_at)
    if settled:
        lines.append(f"Settled since the last review: {settled}.")
    left_out = file.suggestions_left_out + file.pre_existing_left_out
    if left_out:
        lines.append(
            f"Left out of this round: {file.suggestions_left_out} suggestions and "
            f"{file.pre_existing_left_out} pre-existing defects."
        )
    if file.completed:
        rounds = f" Rounds that ended with an open critical: {file.rounds}."
        lines.append("The review completed." + (rounds if file.rounds else ""))
    else:
        lines.append(f"The review did not complete: {file.not_completed_reason}")
    lines.append(
        f"Cost: ${file.cost_usd:.2f} for this review, "
        f"${file.pull_request_cost_usd:.2f} for the change so far."
    )
    lines += [
        f"    {model}: ${cost:.2f}" for model, cost in file.cost_by_model_usd.items()
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
