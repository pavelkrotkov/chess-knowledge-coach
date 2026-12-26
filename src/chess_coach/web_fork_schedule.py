"""Show only authorized execution attempts and current scheduled starts."""

import sqlite3

from .objective_fork_contract import MISS_VERSION
from .objective_fork_list import candidates
from .objective_fork_source import resolve
from .recurrence_snapshot import read_snapshot
from .unified_fork_history import ScheduledElsewhere, check_imports
from .unified_fork_schedule import ForkUnavailable, inspect_card
from .unified_source_current import snapshot_hash
from .unified_training_item import source_ref
from .unified_training_owned_fork import SOURCE

LABELS = {
    "resume": "Resume scheduled fork",
    "wait": "Check queued verification",
    "recover": "Finish learning on the verified fork",
}


def library(db, subject):
    page = candidates(db, subject)
    if not db.compat32:
        for item in page["candidates"]:
            try:
                with read_snapshot(db):
                    item.update(_offer(db, subject, item["key"]))
            except (ForkUnavailable, ScheduledElsewhere) as error:
                item["notice"] = str(error)
            except TimeoutError:
                item["notice"] = "Fork history check timed out. Refresh and retry."
            except (ValueError, TypeError, IndexError, KeyError, sqlite3.Error):
                item["notice"] = "Fork source unavailable. Refresh the library."
    return page


def _offer(db, subject, key):
    snapshot = snapshot_hash(resolve(db, MISS_VERSION, key, subject))
    reference = source_ref(subject, MISS_VERSION, key, snapshot)
    item = db.connection.execute(
        """SELECT id FROM training_items WHERE source_type=? AND source_ref=?
        AND skill='fork' AND operation='execute'""",
        (SOURCE, reference),
    ).fetchone()
    if not item:
        check_imports(db, reference)
    active = inspect_card(db, item["id"]) if item else None
    if not active:
        return {"snapshot": snapshot}
    row, action, _ = active
    if row["subject"] != subject:
        raise ForkUnavailable("Reopen the scheduled fork with the original learner spelling.")
    return {"attempt": row["attempt_id"], "label": LABELS[action]}
