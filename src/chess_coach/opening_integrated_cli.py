"""Read the integrated comparison on the existing private CLI database."""

import json
import time

from .opening_decision import inspect
from .opening_integrated_database import database
from .opening_integrated_read import read
from .opening_profile_source import profile
from .opening_queue_files import MAX_BYTES


def _render(value):
    text = json.dumps(value, indent=2, allow_nan=False)
    if len(text.encode()) + 1 > MAX_BYTES:
        raise ValueError("integrated output limit")
    return text


def report(root, subject, game_id, position_id, alternative, *, deadline):
    with database(root, subject) as (db, opened):
        connection = db.connection
        connection.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        try:
            version = connection.execute("PRAGMA data_version").fetchone()[0]
            decision = inspect(db, game_id, position_id, subject, alternative=alternative)
            played = profile(
                db, root, subject, decision, decision["played_uci"], "recent", deadline
            )
            candidate = profile(db, root, subject, decision, alternative, "recent", deadline)
            return read(
                db,
                opened,
                version,
                root,
                subject,
                decision,
                alternative,
                played,
                candidate,
                deadline,
                _render,
            )
        finally:
            connection.set_progress_handler(None, 0)
