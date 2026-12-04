"""Select the legacy or source-bound opening course without engine work."""

import sqlite3

from flask import abort, current_app, request

from .opening_revision_roles import preview as direct
from .tactical_course_budget import PreviewUnavailable
from .tactical_course_deadline import DeadlineConflict, PreviewDeadline


def preview(db, root, learner, game, position, move, mode, *, version=None, deadline=None):
    if mode == "1":
        if version:
            from .opening_study_revision import current

            course = current(
                db,
                root,
                learner,
                game,
                position,
                move,
                version,
                deadline=deadline,
                with_identity=True,
            )
            if course["version"] != version:
                raise ValueError("opening preview version differs")
            return course
        from .opening_recommendation_handoff import preview as recommendation

        return recommendation(db, root, learner, game, position, move, deadline=deadline)
    return direct(db, root, learner, game, position, move)


def read(db, game, position, move, *, deadline=None):
    try:
        return preview(
            db,
            current_app.config["PROJECT_ROOT"],
            current_app.config["SUBJECT"],
            game,
            position,
            move,
            request.args.get("recommendation"),
            version=request.args.get("version") if request.args.get("download") == "1" else None,
            deadline=deadline,
        )
    except (PreviewDeadline, PreviewUnavailable, DeadlineConflict, sqlite3.Error, OSError):
        abort(503, "The course preview could not be checked now. Please try again.")
    except ValueError:
        abort(409 if request.args.get("version") else 404)
    except RuntimeError as error:
        if str(error) != "deep engine is unavailable":
            raise
        abort(503, "The course preview could not be checked now. Please try again.")
