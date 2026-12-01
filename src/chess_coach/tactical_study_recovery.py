"""Validate historical Study requests against retained exact exports."""

from .tactical_course_binding import stored_binding
from .tactical_course_recovery import history
from .tactical_export_contract import contract, validate
from .tactical_export_input import load
from .tactical_study_intents import require_clear
from .tactical_study_part_progress import request_complete
from .tactical_study_preview import preview


def _export(directory, name, version, corpus):
    root = directory.parent.parent
    envelope = load(root, directory / name)
    saved = preview(envelope, version)
    body = validate(saved, corpus)
    exported = envelope["export"]
    if (exported.get("kind"), exported.get("policy")) != contract(body):
        raise ValueError("retained export differs")
    return exported


def study(directory, old, learner, corpus, *, require_retained):
    from .tactical_study_slot import valid

    if not isinstance(old, dict):
        raise ValueError("old Study request unavailable")
    previous = stored_binding(old.get("database"), directory)
    if not valid(old, previous, learner) or old["state"] != "complete" or old["corpus"] != corpus:
        raise ValueError("old Study request is not terminal")
    course = _export(directory, old["file"], old["version"], corpus)
    if not request_complete(directory, learner, old, course):
        raise ValueError("old Study receipt unavailable")
    intent = directory / f"tactical-study-{old['version']}-intent.json"
    require_clear(directory, intent)
    if require_retained and not history(directory / "tactical-study-request.json"):
        raise ValueError("old Study request not retained")
