"""Admit terminal prior tactical preparation after database recovery."""

from .opening_queue_files import MAX_BYTES, read
from .opening_recent_capacity import check as capacity
from .tactical_course_binding import stored_binding
from .tactical_course_recovery import history
from .tactical_study_intents import require_clear
from .tactical_study_recovery import _export, study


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
        study(directory, old_study, learner, corpus, require_retained=False)
    else:
        require_clear(directory, directory / STUDY_SLOT)
    capacity(directory.parent.parent, directory, working=4 * MAX_BYTES)
    history(directory / PREPARE_SLOT, create=True)
    history(directory / SLOT, create=True)
    if old_study is not None:
        history(directory / STUDY_SLOT, create=True)
