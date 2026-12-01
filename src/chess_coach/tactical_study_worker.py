"""Share one bounded private Study job between opening and tactical requests."""

from pathlib import Path

from .opening_queue_files import read
from .opening_queue_location import location
from .opening_queue_lock import lock
from .opening_queue_write import write
from .tactical_study_part_worker import publish_task
from .tactical_study_request import SLOT, configured
from .tactical_study_session import publish_locked
from .tactical_study_slot import valid


def run(db, learner, root):
    root = Path(root)
    directory, database = location(db, root, learner)
    with lock(directory):
        slot = directory / SLOT
        item = read(slot)
        if not valid(item, database, learner) or item["state"] not in {"queued", "incomplete"}:
            return False
        if not configured(root, db, learner, item["corpus"], item["version"]):
            return False
        state = publish_task(root, directory, learner, item, publish_locked)
        write(slot, {**item, "state": state, "turn": "opening"})
        return True
