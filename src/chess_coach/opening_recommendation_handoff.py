"""Create a bounded, versioned handoff from one checked recommendation."""

import time

from .fact_fingerprint import canonical, digest
from .opening_integrated_database import _identity
from .opening_recommendation_narrative import note
from .opening_recommendation_preview import preview as previous
from .opening_recommendation_rationale import rationale
from .opening_recommendation_text import annotate
from .opening_revision_roles import explanation as direct_explanation
from .tactical_course_budget import PreviewUnavailable

VERSION = "opening-revision-course-v5"


def version(source, chapters, value):
    return digest(
        canonical({"schema": VERSION, "course": source, "chapters": chapters, "rationale": value})
    )


def explanation(course):
    return annotate(
        direct_explanation(course["decision"], course["choice"], course["experiment"]),
        note(course["rationale"]),
    )


def convert(old):
    result = {
        **old,
        "schema": VERSION,
        "source_version": old["version"],
        "rationale": rationale(old),
    }
    result["chapters"] = [explanation(result), *old["chapters"][1:]]
    result["version"] = version(old["version"], result["chapters"], result["rationale"])
    return result


def preview(db, root, learner, game, position, move, *, deadline=None):
    return convert(
        previous(db, root, learner, game, position, move, deadline=deadline, with_identity=True)
    )


def checked_explanation(course):
    if (
        version(course["source_version"], course["chapters"], course["rationale"])
        != course["version"]
    ):
        raise ValueError("opening preview version differs")
    return explanation(course)


def confirm(db, identity, generation, course, deadline):
    expected = [*identity, generation]
    if _stamp(db) != expected:
        raise ValueError("opening database changed")
    callback = course.get("_revision_check")
    if callback is not None:
        callback()
    elif course["schema"] == VERSION:
        raise ValueError("opening recommendation confirmation unavailable")
    if _stamp(db) != expected:
        raise ValueError("opening database changed")
    if time.monotonic() >= min(deadline, course.get("_deadline", deadline)):
        raise PreviewUnavailable("opening recommendation deadline reached")


def _stamp(db):
    return [*_identity(db.path)[:3], db.connection.execute("PRAGMA data_version").fetchone()[0]]
