"""The findings file: its shape, reading, writing and checking it, and folding."""

import hashlib
import json
import os
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Any

from ai_code_review.settings import EVIDENCE_KINDS

FORMAT = 2
KINDS = ("critical", "suggestion", "pre_existing")
INPUT_SOURCES = ("fixture", "spec", "schema", "caller")


class FindingsError(ValueError):
    """A findings file that cannot be used, with the reason."""


@dataclass(frozen=True)
class Reproduction:
    """A test file the core ran on the head commit and on the base, and how each went."""

    test_path: str
    test_text: str
    test_command: str
    input_source: str
    input_reference: str
    failed_on_head: bool
    failed_on_base: bool


@dataclass(frozen=True)
class Finding:
    """One thing the review says about the change."""

    id: str
    kind: str
    path: str
    line: int
    anchor: str
    title: str
    body: str
    raised_by: tuple[str, ...]
    evidence: str = ""
    reproduction: Reproduction | None = None
    settled_at: str = ""
    # The reviewers that called it critical, whatever kind it ended as. None in a
    # finding written before the core recorded this.
    raised_as_critical_by: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Candidate:
    """What reviewers say about one line before the core has checked it."""

    raised_by: tuple[str, ...]
    claims_critical: bool
    path: str
    line: int
    anchor: str
    title: str
    body: str
    raised_as_critical_by: tuple[str, ...] = ()


@dataclass(frozen=True)
class FindingsFile:
    """The result of one review, and what the next review of the same change needs."""

    base_commit: str
    head_commit: str
    completed: bool
    core_version: str = ""
    not_completed_reason: str = ""
    last_reviewed_commit: str = ""
    rounds: int = 0
    cost_usd: float = 0.0
    pull_request_cost_usd: float = 0.0
    cost_by_model_usd: dict[str, float] = field(default_factory=dict)
    seconds: float = 0.0
    seconds_by_model: dict[str, float] = field(default_factory=dict)
    suggestions_left_out: int = 0
    pre_existing_left_out: int = 0
    findings: tuple[Finding, ...] = ()


def finding_id(path: str, anchor: str) -> str:
    """Name a finding by its file and its line's text, so a moved line keeps its id."""
    text = f"{path}\n{' '.join(anchor.split())}"
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def fold_candidates(candidates: Iterable[Candidate]) -> tuple[Candidate, ...]:
    """Fold candidates about the same line of the same file into one.

    The folded candidate names every reviewer that raised it, and those that called it
    critical. It claims a critical if any of them did, and keeps the words of the first
    that did, or of the first.
    """
    folded: dict[str, Candidate] = {}
    for candidate in candidates:
        key = finding_id(candidate.path, candidate.anchor)
        kept = folded.get(key)
        if kept is None:
            folded[key] = candidate
            continue
        worded = candidate if candidate.claims_critical > kept.claims_critical else kept
        folded[key] = replace(
            worded,
            raised_by=tuple(dict.fromkeys(kept.raised_by + candidate.raised_by)),
            claims_critical=kept.claims_critical or candidate.claims_critical,
            raised_as_critical_by=tuple(
                dict.fromkeys(
                    kept.raised_as_critical_by + candidate.raised_as_critical_by
                )
            ),
        )
    return tuple(folded.values())


def write_findings_file(file: FindingsFile, path: Path) -> None:
    """Check the findings file, then write it whole or not at all."""
    check_findings_file(file)
    text = json.dumps({"format": FORMAT, **asdict(file)}, indent=2) + "\n"
    partial = path.with_name(path.name + ".partial")
    partial.write_text(text)
    os.replace(partial, path)


def read_findings_file(path: Path) -> FindingsFile:
    """Read a findings file, refusing one that is missing or not well formed."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise FindingsError(
            f"{path} cannot be read as a findings file: {error}"
        ) from error
    return parse_findings_file(data)


def parse_findings_file(data: object) -> FindingsFile:
    """Turn the content of a findings file into its shape, refusing what does not fit."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise FindingsError(f"a findings file is an object with format {FORMAT}")
    content = {name: value for name, value in data.items() if name != "format"}
    # A file written before the core timed the models has no times; it reads as zero.
    content.setdefault("seconds", 0.0)
    content.setdefault("seconds_by_model", {})
    values = _values(FindingsFile, content, "the findings file")
    if not isinstance(values["findings"], list):
        raise FindingsError("findings must be a list")
    for name in ("cost_by_model_usd", "seconds_by_model"):
        by_model = values[name]
        if not isinstance(by_model, dict) or not all(
            isinstance(number, int | float) and not isinstance(number, bool)
            for number in by_model.values()
        ):
            raise FindingsError(f"{name} must give a number for each model")
    values["findings"] = tuple(_parse_finding(item) for item in values["findings"])
    file = FindingsFile(**values)
    check_findings_file(file)
    return file


def check_findings_file(file: FindingsFile) -> None:
    """Refuse a findings file that breaks a rule the gate or the next review relies on."""
    if not file.base_commit or not file.head_commit:
        raise FindingsError("a findings file names its base commit and its head commit")
    if file.completed == bool(file.not_completed_reason):
        raise FindingsError(
            "a review that did not complete says why, and a completed one gives no reason"
        )
    if file.completed and file.last_reviewed_commit != file.head_commit:
        raise FindingsError(
            "a completed review's last reviewed commit is its head commit"
        )
    counts = (
        file.rounds,
        file.cost_usd,
        file.pull_request_cost_usd,
        file.suggestions_left_out,
        file.pre_existing_left_out,
        *file.cost_by_model_usd.values(),
        file.seconds,
        *file.seconds_by_model.values(),
    )
    if min(counts) < 0:
        raise FindingsError("a count, a cost or a time must not be negative")
    ids = [finding.id for finding in file.findings]
    if len(set(ids)) != len(ids):
        raise FindingsError("two findings have the same id")
    for finding in file.findings:
        _check_finding(finding)


def _check_finding(finding: Finding) -> None:
    """Refuse a finding that is not well formed."""
    where = f"finding {finding.id or '(no id)'}"
    if not (finding.id and finding.path and finding.title and finding.raised_by):
        raise FindingsError(f"{where} needs an id, a path, a title and who raised it")
    if finding.kind not in KINDS:
        raise FindingsError(f"{where} has the unknown kind {finding.kind!r}")
    if finding.line < 0:
        raise FindingsError(f"{where} has a negative line")
    if not set(finding.raised_as_critical_by or ()) <= set(finding.raised_by):
        raise FindingsError(
            f"{where} was called critical by someone who did not raise it"
        )
    if finding.evidence not in ("", *EVIDENCE_KINDS):
        raise FindingsError(f"{where} has evidence the core cannot check")
    if (finding.evidence == "reproduction") != (finding.reproduction is not None):
        raise FindingsError(
            f"{where} must carry a reproduction exactly when it is its evidence"
        )
    if finding.kind == "critical":
        _check_critical(finding, where)
    reproduction = finding.reproduction
    if finding.kind == "pre_existing" and not (
        reproduction and reproduction.failed_on_head and reproduction.failed_on_base
    ):
        raise FindingsError(
            f"{where} is pre-existing, so its reproduction fails on head and on base"
        )
    if reproduction and (
        reproduction.input_source not in INPUT_SOURCES or not reproduction.input_reference
    ):
        raise FindingsError(
            f"{where} must name where its reproduction's input comes from"
        )


def _check_critical(finding: Finding, where: str) -> None:
    """Refuse a critical without evidence the core checked."""
    if not finding.evidence:
        raise FindingsError(f"{where} is critical without evidence the core checked")
    reproduction = finding.reproduction
    if reproduction and (not reproduction.failed_on_head or reproduction.failed_on_base):
        raise FindingsError(
            f"{where} is critical, so its reproduction fails on head and passes on base"
        )


def _parse_finding(data: object) -> Finding:
    """Turn one finding of a findings file into its shape."""
    if isinstance(data, dict):
        # A finding written before the core recorded who called it critical.
        data = {"raised_as_critical_by": None, **data}
    values = _values(Finding, data, "a finding")
    for name in ("raised_by", "raised_as_critical_by"):
        models = values[name]
        if models is None and name == "raised_as_critical_by":
            continue
        if not isinstance(models, list) or not all(isinstance(v, str) for v in models):
            raise FindingsError(f"a finding: {name} must be a list of strings")
        values[name] = tuple(models)
    if values["reproduction"] is not None:
        reproduction = _values(Reproduction, values["reproduction"], "a reproduction")
        values["reproduction"] = Reproduction(**reproduction)
    return Finding(**values)


def _values(shape: Any, data: object, where: str) -> dict[str, Any]:
    """Return the object's values, refusing a missing, unknown or wrongly typed one."""
    if not isinstance(data, dict):
        raise FindingsError(f"{where} must be an object")
    expected = {field.name: field.type for field in fields(shape)}
    different = sorted(set(data) ^ set(expected))
    if different:
        raise FindingsError(
            f"{where} has missing or unknown fields: {', '.join(different)}"
        )
    values = dict(data)
    for name, value in data.items():
        values[name] = _plain_value(expected[name], value, f"{where}: {name}")
    return values


def _plain_value(expected: object, value: Any, where: str) -> Any:
    """Return a text, number or yes-or-no value in its type, or refuse it."""
    is_number = isinstance(value, int | float) and not isinstance(value, bool)
    if expected is float and is_number:
        return float(value)
    fits: dict[object, bool] = {
        str: isinstance(value, str),
        bool: isinstance(value, bool),
        int: is_number and isinstance(value, int),
        float: False,
    }
    if not fits.get(expected, True):
        raise FindingsError(f"{where} has the wrong type")
    return value
