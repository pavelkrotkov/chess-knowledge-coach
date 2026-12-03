"""Read the selected private database for bounded branch nominations."""

import json
import sqlite3

from .opening_explore_view import report as explore_report
from .opening_profile_cli_db import private_database
from .opening_queue_files import MAX_BYTES
from .tactical_course_budget import PreviewUnavailable
from .tactical_course_deadline import PreviewDeadline


def _summary(found, revision):
    result = {
        "nomination": found["fork_nomination"],
        "branch_targets": found["branch_targets"],
        "sample": found["sample"],
        "coverage": found["coverage"],
        "scanned": found["scanned"],
        "occurrences_checked": found["occurrences_checked"],
        "partial": found["partial"],
    }
    if revision:
        result["judgments"] = found["revision_judgments"]
    return result


def report(root, learner, database, *, revision=False, render=None):
    if root is None:
        raise ValueError("project root required")
    try:
        with private_database(root, learner, database=database) as db:
            if render is not None:
                return explore_report(
                    db,
                    root,
                    learner,
                    fork=True,
                    revision=revision,
                    render=lambda found: render(_summary(found, revision)),
                )
            found = explore_report(db, root, learner, fork=True, revision=revision)
            return _summary(found, revision)
    except (OSError, ValueError, TimeoutError, sqlite3.Error, PreviewUnavailable, PreviewDeadline):
        result = {
            "nomination": {"status": "withheld", "reason": "source_or_deadline"},
            "branch_targets": {"status": "withheld", "reason": "source_or_deadline"},
        }
        return render(result) if render is not None else result


def _encode(value):
    result = json.dumps(value, indent=2, allow_nan=False)
    if len(result.encode()) + 1 > MAX_BYTES:
        raise ValueError("opening output limit")
    return result


def rendered(root, learner, database, *, revision=False):
    return report(root, learner, database, revision=revision, render=_encode)
