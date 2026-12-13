"""Runs every reviewer at the same time and collects their candidate findings."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from ai_code_review.findings import Candidate
from ai_code_review.models import (
    BROKEN_BY_WHAT_IT_WAS_GIVEN,
    OPENROUTER,
    ModelError,
    Spending,
    ask_model,
    read_json_answer,
    without_model_keys,
)
from ai_code_review.run_git import run_git
from ai_code_review.saved_answers import (
    empty_answers_folder,
    rename_to_first_answer,
    save_answer,
)
from ai_code_review.scope import Scope
from ai_code_review.settings import Settings
from ai_code_review.test_runs import CannotRunTests
from ai_code_review.tools_for_models import file_tools, run_test_tool

PROMPTS = Path(__file__).parent / "prompts"
Ask = Callable[..., str]
Report = Callable[[str], None]


def report_nothing(line: str) -> None:
    """Stand in where nobody is watching a review's progress."""


@dataclass(frozen=True)
class ReviewResult:
    """Every reviewer's candidates, or why the review did not complete."""

    candidates: tuple[Candidate, ...] = ()
    not_completed_reason: str = ""


def review_change(
    checkout: Path,
    scope: Scope,
    settings: Settings,
    spending: Spending,
    ask: Ask = ask_model,
    report: Report = report_nothing,
    answers_folder: Path | None = None,
) -> ReviewResult:
    """Ask every reviewer for candidates; the review completes only if all answer.

    With a folder, each answer is saved there as it arrives, before it is read, in
    place of the answers an earlier review saved.
    """
    if answers_folder:
        try:
            empty_answers_folder(answers_folder)
        except OSError as error:
            report(f"{answers_folder} could not be emptied: {error}")
    system = (PROMPTS / "reviewer.md").read_text()
    prompt = describe_change(scope)

    def one_reviewer(model: str) -> tuple[Candidate, ...]:
        tools = (
            *file_tools(checkout, scope.head_commit),
            run_test_tool(checkout, scope.merge_base, scope.head_commit, settings),
        )

        def problem_with(answer: str) -> str:
            """Keep the answer for a person to read, then say why it cannot be read."""
            # Saved before it is read: an answer that breaks the core raises here.
            if answers_folder:
                _save(answers_folder, model, answer, report)
            try:
                _candidates(checkout, scope.head_commit, model, answer)
            except ModelError as error:
                report(f"{model} was asked again: {error}")
                if answers_folder:
                    _keep_as_first_answer(answers_folder, model, report)
                return str(error)
            return ""

        try:
            answer = ask(
                OPENROUTER,
                model,
                system,
                prompt,
                tools,
                spending,
                problem_with=problem_with,
            )
            if answers_folder:
                _save(answers_folder, model, answer, report)
            found = _candidates(checkout, scope.head_commit, model, answer)
        except (ModelError, CannotRunTests, *BROKEN_BY_WHAT_IT_WAS_GIVEN):
            report(f"{model} did not answer; ${spending.spent_usd:.2f} spent so far")
            raise
        number = counted(len(found), "finding")
        report(f"{model} answered: {number}; ${spending.spent_usd:.2f} spent so far")
        return found

    with ThreadPoolExecutor(max_workers=len(settings.reviewers)) as pool:
        answers = [pool.submit(one_reviewer, model) for model in settings.reviewers]
    candidates: list[Candidate] = []
    problems = []
    for model, answer in zip(settings.reviewers, answers, strict=True):
        try:
            candidates += answer.result()
        except ModelError as error:
            problems.append(f"{model} did not answer: {error}")
        except CannotRunTests as error:
            problems.append(f"a test run {model} asked for could not be made: {error}")
        except BROKEN_BY_WHAT_IT_WAS_GIVEN as error:
            problems.append(
                f"{model} did not answer: its answer broke the core: {error!r}"
            )
    if problems:
        return ReviewResult(not_completed_reason="; ".join(problems))
    return ReviewResult(candidates=tuple(candidates))


def _save(folder: Path, name: str, answer: str, report: Report) -> None:
    """Save a reviewer's answer; a save that fails is reported and stops nothing."""
    try:
        # On GitHub the folder is uploaded, so a key is replaced here as in a reason.
        save_answer(folder, name, without_model_keys(answer))
    except (OSError, ValueError) as error:
        report(f"{name}'s answer could not be saved: {error}")


def _keep_as_first_answer(folder: Path, model: str, report: Report) -> None:
    """Rename the saved answer, so the second answer does not take its place."""
    try:
        rename_to_first_answer(folder, model)
    except OSError as error:
        report(f"{model}'s first answer was not renamed: {error}")


def counted(number: int, noun: str) -> str:
    """Write a count with its noun, as in `1 finding` and `2 findings`."""
    return f"{number} {noun}" + ("" if number == 1 else "s")


def describe_change(scope: Scope) -> str:
    """Lay out the project's files as they were at the base, then the diff."""
    parts = [
        f"## {path}, as it was before the change\n\n{text}"
        for path, text in scope.project_files.items()
    ]
    parts += [
        f"## {path}, the file of this work\n\n{text}"
        for path, text in scope.work_files.items()
    ]
    parts.append(f"## The diff\n\n{scope.diff}")
    return "\n\n".join(parts)


def _candidates(
    checkout: Path, head_commit: str, model: str, answer: str
) -> tuple[Candidate, ...]:
    """Turn one reviewer's answer into candidates, each tied to its line at head."""
    if not answer.strip():
        raise ModelError("its answer was empty")
    data = read_json_answer(answer)
    items = data.get("findings") if data else None
    if not isinstance(items, list):
        raise ModelError("its answer was not the JSON object asked for")
    files: dict[str, list[str]] = {}
    candidates = []
    for item in items:
        path = item.get("path") if isinstance(item, dict) else None
        title = item.get("title") if isinstance(item, dict) else None
        if not (isinstance(path, str) and path and isinstance(title, str) and title):
            raise ModelError("its answer held a finding without a path or a title")
        line = item.get("line")
        # A claim that something does not exist needs a lookup the core does not have.
        if item.get("claims_something_does_not_exist"):
            continue
        if path not in files:
            files[path] = run_git(checkout, "show", f"{head_commit}:{path}")[
                1
            ].splitlines()
        is_a_number = isinstance(line, int) and not isinstance(line, bool)
        on_a_line = is_a_number and 1 <= line <= len(files[path])
        candidates.append(
            Candidate(
                raised_by=(model,),
                claims_critical=item.get("kind") == "critical",
                raised_as_critical_by=(model,) if item.get("kind") == "critical" else (),
                path=path,
                line=line if on_a_line else 0,
                # Without a line to stand on, the title keeps unlike findings apart.
                anchor=files[path][line - 1] if on_a_line else title,
                title=title,
                body=str(item.get("body", "")),
            )
        )
    return tuple(candidates)
