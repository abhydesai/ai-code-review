"""Has the verifier write a reproduction for each critical candidate, and sets kinds."""

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from ai_code_review.findings import (
    INPUT_SOURCES,
    Candidate,
    Finding,
    Reproduction,
    finding_id,
)
from ai_code_review.models import ANTHROPIC, Spending, ask_model, read_json_answer
from ai_code_review.review import PROMPTS, Ask, Report, describe_change, report_nothing
from ai_code_review.run_git import is_file_at
from ai_code_review.scope import Scope
from ai_code_review.settings import Settings
from ai_code_review.test_runs import (
    RefusedTestRun,
    RunResult,
    run_test_on_head_and_base,
)
from ai_code_review.tools_for_models import file_tools, run_test_tool
from ai_code_review.weakened_checks import WeakenedCheck

RunTest = Callable[..., tuple[RunResult, RunResult]]
THE_CORE = "ai-code-review"


def verify_candidates(
    checkout: Path,
    scope: Scope,
    settings: Settings,
    candidates: Sequence[Candidate],
    weakened_checks: Sequence[WeakenedCheck],
    spending: Spending,
    ask: Ask = ask_model,
    run_test: RunTest = run_test_on_head_and_base,
    report: Report = report_nothing,
) -> tuple[Finding, ...]:
    """Turn weakened checks and candidates into findings, each with its checked kind.

    A candidate stays critical only when its reproduction, run here, fails on head and
    passes on base. One that fails on both is pre-existing. Any other is a suggestion.
    """
    findings = {}
    for check in weakened_checks:
        finding = _from_weakened_check(check, settings)
        findings[finding.id] = finding
    for candidate in candidates:
        if finding_id(candidate.path, candidate.anchor) in findings:
            continue
        if candidate.claims_critical and "reproduction" in settings.critical_evidence:
            finding = _verified(
                checkout, scope, settings, candidate, spending, ask, run_test
            )
            where = f"{finding.path}:{finding.line}"
            report(
                f"verified {where} as {finding.kind}; ${spending.spent_usd:.2f} so far"
            )
        else:
            finding = _finding(candidate, "suggestion")
        findings[finding.id] = finding
    return tuple(findings.values())


def _from_weakened_check(check: WeakenedCheck, settings: Settings) -> Finding:
    """Make a weakened check a critical, unless the project turned that evidence off.

    A changed setting and a removed test are suggestions, because the core cannot tell
    whether they weaken anything.
    """
    counts = check.blocks and "weakened_check" in settings.critical_evidence
    body = "Found by comparing the change with the base, without a model."
    if check.blocks:
        title = f"The change weakens a check: it {check.what}"
    else:
        title = f"The change touches a check: it {check.what}"
        body += " The program does not judge whether this weakens the check."
    return Finding(
        id=finding_id(check.path, check.anchor),
        kind="critical" if counts else "suggestion",
        path=check.path,
        line=check.line,
        anchor=check.anchor,
        title=title,
        body=body,
        raised_by=(THE_CORE,),
        evidence="weakened_check" if counts else "",
        raised_as_critical_by=(THE_CORE,) if counts else (),
    )


def _finding(candidate: Candidate, kind: str, note: str = "", **more: Any) -> Finding:
    """Make a candidate a finding of this kind, with a note on why if there is one."""
    return Finding(
        id=finding_id(candidate.path, candidate.anchor),
        kind=kind,
        path=candidate.path,
        line=candidate.line,
        anchor=candidate.anchor,
        title=candidate.title,
        body=f"{candidate.body}\n\n{note}".strip(),
        raised_by=candidate.raised_by,
        raised_as_critical_by=candidate.raised_as_critical_by,
        **more,
    )


def _verified(
    checkout: Path,
    scope: Scope,
    settings: Settings,
    candidate: Candidate,
    spending: Spending,
    ask: Ask,
    run_test: RunTest,
) -> Finding:
    """Ask the verifier for a reproduction, run it, and set the kind from the result."""
    tools = (
        *file_tools(checkout, scope.head_commit),
        run_test_tool(checkout, scope.merge_base, scope.head_commit, settings),
    )
    commands = ", ".join(f"`{command}`" for command in settings.test_commands)
    prompt = (
        f"## The finding\n\n{candidate.path}:{candidate.line}\n{candidate.title}\n\n"
        f"{candidate.body}\n\nAllowed test commands: {commands}\n\n"
        f"{describe_change(scope)}"
    )
    system = (PROMPTS / "verifier.md").read_text()
    answer = ask(ANTHROPIC, settings.verifier, system, prompt, tools, spending)
    given = read_json_answer(answer) or {}
    problem = _problem_with(given, checkout, scope)
    if problem:
        return _finding(candidate, "suggestion", f"Raised as critical. {problem}")
    try:
        head, base = run_test(
            checkout,
            scope.merge_base,
            scope.head_commit,
            given["test_path"],
            given["test_text"],
            given["test_command"],
            settings.test_commands,
        )
    except RefusedTestRun as refused:
        note = f"Raised as critical. Its reproduction was refused: {refused}."
        return _finding(candidate, "suggestion", note)
    if not _a_test_failed(head) or not (base.passed or _a_test_failed(base)):
        note = "Raised as critical. Its reproduction did not show the defect."
        return _finding(candidate, "suggestion", note)
    reproduction = Reproduction(
        test_path=given["test_path"],
        test_text=given["test_text"],
        test_command=given["test_command"],
        input_source=given["input_source"],
        input_reference=given["input_reference"],
        failed_on_head=True,
        failed_on_base=not base.passed,
    )
    return _finding(
        candidate,
        "critical" if base.passed else "pre_existing",
        evidence="reproduction",
        reproduction=reproduction,
    )


def _a_test_failed(result: RunResult) -> bool:
    """Say whether the run ended with a failed test, not a time limit or a broken run.

    pytest and Vitest both leave with 1 when a test failed. pytest leaves with another
    code when it could not collect or run the file.
    """
    return not result.timed_out and result.exit_code == 1


def _problem_with(given: dict[str, Any], checkout: Path, scope: Scope) -> str:
    """Say what keeps the verifier's answer from being a reproduction, if anything."""
    if "no_reproduction" in given:
        return f"The verifier found no reproduction: {given['no_reproduction']}"
    names = ("test_path", "test_text", "test_command", "input_source", "input_reference")
    if not all(isinstance(given.get(name), str) and given[name] for name in names):
        return "The verifier's answer was not a reproduction."
    if given["input_source"] not in INPUT_SOURCES:
        return "Its reproduction does not say where its input comes from."
    referenced = given["input_reference"].rsplit(":", 1)[0]
    # The work's file is deleted before a merge, so a file the verifier was given counts.
    given_files = {*scope.project_files, *scope.work_files}
    at_head = is_file_at(checkout, scope.head_commit, referenced)
    if not at_head and referenced not in given_files:
        return (
            f"Its reproduction takes its input from {referenced}, which does not exist."
        )
    return ""
