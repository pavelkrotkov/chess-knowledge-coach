"""Verify exact selected-part receipts against their parent membership."""

from .tactical_study_part_membership import matches


def exact(directory, learner, target):
    """Read a receipt only when its owner and original parent membership match."""
    from .deep_selection_source import learner_key
    from .tactical_study_receipt import exact as exact_receipt
    from .tactical_study_receipt_binding import timestamp

    state = intent(directory, target["course_sha256"])
    if not isinstance(state, dict) or not matches(state, target):
        return None
    delivery = state["tactical_delivery"]
    if (delivery.get("version"), delivery.get("owner")) != (
        "tactical-study-exposure-v1",
        learner_key(learner),
    ):
        return None
    entries = delivery["chapters"]
    if len(entries) != len(target["course"]["chapters"]):
        return None
    if not all(timestamp(entry.get("verified_at")) for entry in entries.values()):
        return None
    return exact_receipt(directory, learner, target["course_sha256"], target["course"])


def intent(directory, version):
    from .opening_queue_files import read
    from .study_remote import StudyError

    path = directory / f"tactical-study-{version}-intent.json"
    state = read(path)
    if state is None and not path.exists() and not path.is_symlink():
        return None
    if not isinstance(state, dict) or state.get("course_sha256") != version:
        raise StudyError("part intent unavailable")
    return state
