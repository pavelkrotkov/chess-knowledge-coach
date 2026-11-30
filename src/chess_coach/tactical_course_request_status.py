"""Read the status of one private course preparation request."""

from .opening_queue_files import read
from .opening_queue_location import location
from .tactical_course_offer import PREPARE_SLOT, SLOT


def status(db, root, learner, corpus, offered=None):
    """Read status without opening the learner database or rebuilding a course."""
    from .tactical_course_request import valid

    try:
        directory, database = location(db, root, learner)
        item = read(directory / PREPARE_SLOT)
        if item is None:
            return None
        if not valid(item, database, learner, corpus):
            return "unavailable"
        if offered is not None and read(directory / SLOT) != offered:
            return "unavailable"
        return _state(item, offered)
    except (OSError, ValueError, TypeError, KeyError):
        return "unavailable"


def _state(item, offered):
    # A saved completion belongs only to its matching offer. If the offer was
    # replaced, report that change instead of attributing the newer course to it.
    if item.get("offer"):
        if offered == item["offer"]:
            return "complete"
        if item["state"] == "complete" or offered != item.get("previous_offer"):
            return "superseded" if offered else "unavailable"
    return item["state"]
