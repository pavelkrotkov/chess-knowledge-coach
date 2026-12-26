"""Owner-only navigation beyond the library and receipt previews."""

from flask import abort, current_app, render_template, request

from .unified_defense_resume import resume
from .web_db import database
from .web_defense_schedule import offer
from .web_unified_actions import unified_practice as unified_practice


@unified_practice.get("/unified/defenses/check/<key>")
def check_defense(key):
    db = database()
    if db.compat32:
        abort(404)
    try:
        subject = current_app.config["SUBJECT"]
        item = {"key": key, **offer(db, subject, key, request.args.get("cursor"))}
    except (ValueError, KeyError, TypeError, IndexError):
        abort(404)
    return render_template("defense_check.html", item=item)


@unified_practice.get("/unified/defenses/resume")
def resume_defenses():
    db = database()
    if db.compat32:
        abort(404)
    try:
        attempts, more = resume(db, current_app.config["SUBJECT"], request.args.get("after"))
    except ValueError:
        abort(404)
    return render_template("defense_resume.html", attempts=attempts, more=more)
