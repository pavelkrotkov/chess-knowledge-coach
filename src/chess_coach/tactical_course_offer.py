"""Offer one exact, privately exported tactical course to its learner."""

import os
from datetime import UTC, datetime
from types import SimpleNamespace

from .deep_selection_source import learner_key
from .opening_queue_files import read
from .opening_queue_location import location
from .opening_queue_lock import lock
from .opening_queue_write import staged, sync

SLOT = "tactical-course-offer.json"
STUDY_SLOT = "tactical-study-request.json"
PREPARE_SLOT = "tactical-course-request.json"
VERSION = "tactical-course-offer-v1"


def offer(root, database, subject, output, export, budget, *, enabled):
    if not enabled:
        return
    directory, identity = location(SimpleNamespace(path=database), root, subject)
    with lock(directory):
        _offer_locked(directory, item(identity, subject, output, export), budget)


def item(identity, subject, output, export):
    return {
        "version": VERSION,
        "database": identity,
        "owner": learner_key(subject),
        "file": output.name,
        "hash": export["export_sha256"],
        "prepared_at": datetime.now(UTC).isoformat(),
    }


def _offer_locked(directory, item, budget):
    slot = directory / SLOT
    if slot.exists() or slot.is_symlink():
        previous = read(slot)
        if (
            not isinstance(previous, dict)
            or (previous.get("version"), previous.get("owner")) != (VERSION, item["owner"])
            or set(previous) != set(item)
        ):
            raise ValueError("existing course offer has an unexpected format")
        if previous["database"] != item["database"]:
            from .tactical_course_recovery import history

            if not history(slot):
                raise ValueError("old course offer not retained")
    with staged(slot, item) as temporary, budget.publication():
        os.replace(temporary, slot)
    sync(directory)
