"""Show checked private opening contexts without recording learning activity."""

import time

from flask import abort, current_app, render_template, request

from .opening_context_inventory import SECONDS, confirm, inventory
from .opening_context_web_output import output, preference
from .opening_integrated_database import database as open_database
from .tactical_course_deadline import PreviewDeadline
from .web_db import database as web_database


def show():
    deadline = time.monotonic() + SECONDS
    root, subject = current_app.config["PROJECT_ROOT"], current_app.config["SUBJECT"]
    try:
        with open_database(root, subject, selected=web_database().path) as (db, identity):
            generation = db.connection.execute("PRAGMA data_version").fetchone()[0]
            choice = request.args.get("choice")
            selected_preference = preference(request.args.get("prefer_less_new_material"), choice)
            state = {}
            report = inventory(
                db,
                root,
                subject,
                deadline=deadline,
                annotation=choice,
                preference=selected_preference,
                request_state=state,
            )
            response, prepared = output(
                report, choice, request.args.get("download") == "1", request.args.get("version")
            )
            if not prepared:
                if time.monotonic() >= deadline:
                    raise ValueError("opening context output unavailable")
                return response, 503
            confirm(db, root, subject, state, identity, generation)
            return response
    except ValueError:
        if request.args.get("choice"):
            abort(409, "The opening selection or its source changed. Open a new preview.")
        return render_template("opening_contexts.html", report={"status": "unavailable"}), 503
    except (Exception, PreviewDeadline):
        return render_template("opening_contexts.html", report={"status": "unavailable"}), 503
