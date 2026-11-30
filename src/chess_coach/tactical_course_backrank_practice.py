"""Select and build the unfamiliar back-rank rehearsal."""

from .course_guidance import attribution, challenge
from .course_pgn import chapter
from .fact_fingerprint import canonical, digest
from .related_backrank_contract import defense_version
from .related_transfer_admission import admit
from .tactical_course_related import GENERAL_EMPTY
from .tactical_course_thematic_exposure import exposure
from .unified_sources import resolve_source

EXPOSURE_UNKNOWN = "related delivery coverage unavailable"


def unexposed(db, subject, items, budget, artifact, saved):
    unknown = False
    for item in items:
        budget.check()
        if saved is not None and (item["version"], item["key"]) != (saved["version"], saved["key"]):
            continue
        status = exposure(db, subject, item["prompt_key"], artifact)
        if status == "not_recorded":
            return item, None
        unknown |= status != "provided"
    return None, EXPOSURE_UNKNOWN if unknown else GENERAL_EMPTY


def practice(db, subject, choice, selected, item):
    reference = digest(canonical([selected[4], item["type"], item["version"], item["key"]]))
    kind, version, key, binding, lines = admit(
        selected, reference, defense_version(selected[0]), "backrank_defense"
    )
    snapshot = resolve_source(db, kind, version, key, subject=subject)
    if lines is not None:
        snapshot = {**snapshot, "lines": lines}
    credit = attribution(db, kind, version, snapshot)
    color = snapshot["learner_color"].capitalize()
    note = f"Related unfamiliar back-rank defense. {credit}"
    guidance = (
        f"Ungraded rehearsal. {color} to move. Find a defense against the witnessed "
        "immediate back-rank threat, then reveal the supplied line. Other moves and later risks "
        f"are not graded here. {note} Use {challenge(choice, protection=True)} for local "
        "alternative-aware practice. Study activity does not update your coach practice record."
    )
    return chapter(
        "Practice a back-rank defense",
        note,
        snapshot,
        {"type": kind, "version": version, "key": key, "binding": binding},
        guidance=guidance,
    )
