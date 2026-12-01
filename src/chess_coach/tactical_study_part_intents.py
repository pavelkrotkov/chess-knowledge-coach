"""Prevent a different part write while an earlier outcome is unresolved."""

from .study_remote import StudyError
from .tactical_study_part_receipt import exact, intent


def require_no_other_pending(directory, learner, items, current):
    for item in items:
        version = item["target"]["course_sha256"]
        if version == current:
            continue
        state = intent(directory, version)
        if state is None:
            continue
        if state.get("complete") is True:
            if exact(directory, learner, item["target"]) is None:
                raise StudyError("part receipt unavailable")
            continue
        _require_unwritten(state)


def _require_unwritten(state):
    if (type(state.get("complete")), type(state.get("create_pending"))) != (bool, bool):
        raise StudyError("part intent unavailable")
    chapters = state.get("chapters")
    if not isinstance(chapters, list) or not set(chapters) <= {"new", "pending", "done"}:
        raise StudyError("part intent unavailable")
    if state.get("create_pending") is True or state.get("study") is not None:
        raise StudyError("another part outcome remains unresolved")
    if any(value != "new" for value in chapters):
        raise StudyError("another part outcome remains unresolved")
