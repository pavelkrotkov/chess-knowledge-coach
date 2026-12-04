"""Render a selected recommendation while its checked source stays open."""

import json
import time

from .opening_integrated_database import database
from .opening_queue_files import MAX_BYTES
from .opening_recommendation_handoff import confirm, preview
from .opening_recommendation_preview import SECONDS


def report(root, subject, game_id, position_id, alternative, *, deadline=None):
    deadline = (
        min(deadline, time.monotonic() + SECONDS)
        if deadline is not None
        else time.monotonic() + SECONDS
    )
    with database(root, subject) as (db, identity):
        generation = db.connection.execute("PRAGMA data_version").fetchone()[0]
        course = preview(db, root, subject, game_id, position_id, alternative, deadline=deadline)
        value = {key: item for key, item in course.items() if not key.startswith("_")}
        text = json.dumps(value, indent=2, allow_nan=False)
        if len(text.encode()) + 1 > MAX_BYTES:
            raise ValueError("opening recommendation output limit")
        confirm(db, identity, generation, course, deadline)
        return text
