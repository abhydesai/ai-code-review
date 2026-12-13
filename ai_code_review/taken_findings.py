"""Records which findings of a change were taken into the code."""

import json
from pathlib import Path

from ai_code_review.review_records import Record, RecordsError, change_folder_name

TAKEN_FILE = "taken.json"


def record_taken(
    records: Path, project: str, found: list[Record], ids: list[str], change: str = ""
) -> dict[str, list[str]]:
    """Add the finding ids to the taken file of their change, and return them by change.

    A finding is looked up among the project's recorded reviews. An id no review holds
    is refused, and so is one that several changes hold when no change is named.
    """
    change = change_folder_name(change)
    by_change: dict[str, list[str]] = {}
    for finding_id in ids:
        holders = sorted(
            {
                record.change
                for record in found
                if record.project == project
                and (not change or record.change == change)
                and any(finding.id == finding_id for finding in record.review.findings)
            }
        )
        where = f"{project}/{change}" if change else project
        if not holders:
            raise RecordsError(
                f"no recorded review of {where} holds finding {finding_id}"
            )
        if len(holders) > 1:
            raise RecordsError(
                f"finding {finding_id} is in {len(holders)} changes of {project}: "
                f"{', '.join(holders)}. Name one with --change."
            )
        by_change.setdefault(holders[0], []).append(finding_id)
    for holder, taken in by_change.items():
        file = records / project / holder / TAKEN_FILE
        file.write_text(json.dumps(sorted(read_taken(file) | set(taken)), indent=2))
    return by_change


def read_taken(file: Path) -> set[str]:
    """Return the finding ids a taken file lists, or none when there is no file."""
    if not file.is_file():
        return set()
    try:
        listed = json.loads(file.read_text())
    except (OSError, ValueError) as error:
        raise RecordsError(f"{file} could not be read: {type(error).__name__}") from error
    if not isinstance(listed, list) or not all(isinstance(one, str) for one in listed):
        raise RecordsError(f"{file} must hold a list of finding ids")
    return set(listed)
