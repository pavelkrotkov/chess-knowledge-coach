"""Render the authenticated integrated comparison using existing profile owners."""

import sqlite3
import time

from flask import abort, current_app, render_template, request

from .opening_decision import inspect
from .opening_integrated_database import database
from .opening_integrated_read import read
from .opening_profile_source import profile
from .opening_queue_files import MAX_BYTES
from .style_schedule_budget import BudgetExceeded


def _render(value, game_id, position_id, alternative):
    text = render_template(
        "opening_integrated_profile.html",
        result=value,
        game_id=game_id,
        position_id=position_id,
        alternative=alternative,
    )
    if len(text.encode()) > MAX_BYTES:
        abort(413)
    return text


def _read(db, opened, game_id, position_id, root, subject, deadline):
    version = db.connection.execute("PRAGMA data_version").fetchone()[0]
    selected = request.args.get("alternative")
    decision = inspect(db, game_id, position_id, subject, alternative=selected)
    items = decision["catalog"]["items"]
    choice = (
        next((item for item in items if item["uci"] == selected), None)
        if selected
        else (items[0] if items else None)
    )
    if choice is None:
        abort(404)
    alternative = choice["uci"]
    played = profile(db, root, subject, decision, decision["played_uci"], "recent", deadline)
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
        lambda value: _render(value, game_id, position_id, alternative),
    )


def show(game_id, position_id, *, deadline):
    if request.args.get("reference") != "recent":
        abort(400)
    root, subject = current_app.config["PROJECT_ROOT"], current_app.config["SUBJECT"]
    try:
        with database(root, subject, selected=current_app.config["DB_PATH"]) as (db, opened):
            db.connection.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
            try:
                return _read(db, opened, game_id, position_id, root, subject, deadline)
            finally:
                db.connection.set_progress_handler(None, 0)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        sqlite3.Error,
        TimeoutError,
        BudgetExceeded,
    ):
        abort(503)
