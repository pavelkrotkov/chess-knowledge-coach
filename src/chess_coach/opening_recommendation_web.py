"""Hold the checked recommendation database through final rendering."""

import sqlite3
import time

from flask import abort, current_app

from .opening_integrated_database import database
from .opening_queue_files import MAX_BYTES
from .opening_recommendation_handoff import confirm
from .opening_recommendation_preview import SECONDS
from .tactical_course_budget import PreviewUnavailable
from .tactical_course_deadline import DeadlineConflict, PreviewDeadline
from .web_db import database as web_database


def show(game_id, position_id, move, render):
    deadline = time.monotonic() + SECONDS
    try:
        with database(
            current_app.config["PROJECT_ROOT"],
            current_app.config["SUBJECT"],
            selected=web_database().path,
        ) as (db, identity):
            generation = db.connection.execute("PRAGMA data_version").fetchone()[0]
            return render(game_id, position_id, move, db, identity, generation, deadline)
    except (OSError, sqlite3.Error, PreviewUnavailable, PreviewDeadline, DeadlineConflict):
        abort(503, "The course preview could not be checked now. Please try again.")
    except ValueError:
        abort(409, "The course preview changed. Open a new preview.")


def finish(value, db, identity, generation, course, deadline):
    if identity is not None:
        if len(value.encode()) > MAX_BYTES:
            abort(413)
        confirm(db, identity, generation, course, deadline)
    return value
