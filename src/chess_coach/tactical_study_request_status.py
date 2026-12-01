"""Show only the exact local request and verified private receipt."""

from .opening_queue_files import read
from .opening_queue_location import location
from .tactical_study_part_status import summary
from .tactical_study_receipt import exact
from .tactical_study_request import SLOT, configured
from .tactical_study_slot import valid


def status(db, root, learner, corpus, offer, course):
    try:
        directory, database = location(db, root, learner)
        version = offer["hash"]
        item = read(directory / SLOT)
        state = None
        if valid(item, database, learner):
            if (item["version"], item["file"]) == (version, offer["file"]):
                state = item["state"]
            elif item["state"] in {"queued", "incomplete", "stale"}:
                state = "blocked"
        receipt = exact(directory, learner, version, course)
        result = {
            "state": state,
            "receipt": receipt,
            "configured": configured(root, db, learner, corpus, version),
        }
        result.update(summary(directory, learner, course, version, item, state))
        return result
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        return {"state": "unavailable", "receipt": None, "configured": False}
