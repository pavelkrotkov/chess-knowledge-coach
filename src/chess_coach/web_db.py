"""Open one SQLite connection per browser request."""

from flask import abort, current_app, g, request, session

from .db import Database


def database() -> Database:
    if "db" not in g:
        # Operator requests must arrive with their checked connection.
        if current_app.config.get("SYNTHETIC_PRACTICE"):
            abort(503)
        g.db = Database(
            current_app.config["DB_PATH"],
            compatibility=current_app.config["SCHEMA_COMPAT"],
            capture_root=current_app.config["PROJECT_ROOT"],
        )
    return g.db


def current_training():
    attempt = session.get("attempt")
    item_id = session.get("item_id")
    if not isinstance(attempt, str) or type(item_id) is not int:
        abort(404)
    return attempt, item_id


def form_matches(attempt: str, item_id: int) -> bool:
    return request.form.get("attempt") == attempt and request.form.get("item_id") == str(item_id)


def close_database(error):
    db = g.pop("db", None)
    if db is not None:
        db.close()
