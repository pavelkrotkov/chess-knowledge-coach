"""Admit only retained, terminal tactical state from an older database."""

from .opening_queue_files import MAX_BYTES, read
from .opening_queue_location import stored_binding
from .opening_recent_capacity import check as capacity
from .tactical_course_recovery import history
from .tactical_export_contract import contract, validate
from .tactical_export_input import load
from .tactical_study_intents import require_clear
from .tactical_study_preview import preview
from .tactical_study_receipt import exact


def _export(directory, name, version, corpus):
    root = directory.parent.parent
    envelope = load(root, directory / name)
    saved = preview(envelope, version)
    body = validate(saved, corpus)
    exported = envelope["export"]
    if (exported.get("kind"), exported.get("policy")) != contract(body):
        raise ValueError("retained export differs")
    return exported


def study(directory, old, database, learner, corpus, *, require_retained):
    from .tactical_study_slot import valid

    if not isinstance(old, dict):
        raise ValueError("old Study request unavailable")
    previous = stored_binding(old.get("database"), directory)
    if (
        previous == database
        or not valid(old, previous, learner)
        or old["state"] != "complete"
        or old["corpus"] != corpus
    ):
        raise ValueError("old Study request is not terminal")
    course = _export(directory, old["file"], old["version"], corpus)
    if exact(directory, learner, old["version"], course) is None:
        raise ValueError("old Study receipt unavailable")
    intent = directory / f"tactical-study-{old['version']}-intent.json"
    require_clear(directory, intent)
    if require_retained and not history(directory / "tactical-study-request.json"):
        raise ValueError("old Study request not retained")


def preparation(directory, old, database, learner, corpus):
    from .tactical_course_offer import PREPARE_SLOT, SLOT, STUDY_SLOT
    from .tactical_course_offer_read import _item
    from .tactical_course_request import valid

    if not isinstance(old, dict):
        raise ValueError("old course request unavailable")
    previous = stored_binding(old.get("database"), directory)
    if (
        previous == database
        or not valid(old, previous, learner, corpus)
        or old["state"] != "complete"
    ):
        raise ValueError("old course request is not terminal")
    offer = read(directory / SLOT)
    if offer != old.get("offer"):
        raise ValueError("old course offer differs")
    name, version = _item(offer, previous, learner)
    _export(directory, name, version, corpus)
    old_study = read(directory / STUDY_SLOT)
    if old_study is not None:
        study(directory, old_study, database, learner, corpus, require_retained=False)
    else:
        require_clear(directory, directory / STUDY_SLOT)
    capacity(directory.parent.parent, directory, working=4 * MAX_BYTES)
    history(directory / PREPARE_SLOT, create=True)
    history(directory / SLOT, create=True)
    if old_study is not None:
        history(directory / STUDY_SLOT, create=True)
