"""Present a private opening position for an ungraded, read-only self-check."""

from contextlib import closing
from sqlite3 import Error

from flask import current_app, render_template, request

from .db import Database
from .web_repertoire_practice_data import EXAMPLE_LIMIT, practice

EXAMPLE_SLOTS = tuple(str(index) for index in range(1, EXAMPLE_LIMIT + 1))


def show():
    selections = request.args.getlist("example")
    slot = selections[0] if selections else "1"
    if len(selections) > 1 or slot not in EXAMPLE_SLOTS:
        return _unavailable()
    config = current_app.config
    try:
        with closing(
            Database(
                config["DB_PATH"],
                read_only=True,
                compatibility=config["SCHEMA_COMPAT"],
                capture_root=config["PROJECT_ROOT"],
            )
        ) as db:
            options, exercise = practice(db, config["SUBJECT"], int(slot))
    except (Error, OSError, ValueError):
        return render_template(
            "repertoire_practice.html", message="Practice is temporarily unavailable."
        ), 503
    if selections and exercise is None:
        return _unavailable()
    return render_template(
        "repertoire_practice.html", examples=options, exercise=exercise, selection=int(slot)
    )


def _unavailable():
    return render_template("repertoire_practice.html", message="This example is unavailable."), 404
