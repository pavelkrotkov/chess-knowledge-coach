"""Render and export a version-bound, read-only opening course preview."""

from flask import Response, abort, current_app, render_template, request, url_for

from .opening_recommendation_web import finish
from .web_board import board_rows
from .web_db import database
from .web_opening_course_select import read
from .web_tactical_exposure import record


def _study(course, game_id, position_id, move):
    from .opening_study_course import build
    from .opening_study_view import status

    selection = {"game_id": game_id, "position_id": position_id, "move": move}
    try:
        body = build(course, course["version"], game_id, position_id, move)
        return status(
            database(),
            current_app.config["PROJECT_ROOT"],
            current_app.config["SUBJECT"],
            course,
            revision=body,
            selection=selection,
        )
    except (ValueError, TypeError, KeyError):
        return None


def show(game_id, position_id, move):
    if request.args.get("recommendation") == "1":
        from .opening_recommendation_web import show as checked

        return checked(game_id, position_id, move, _show)
    return _show(game_id, position_id, move, database())


def _show(game_id, position_id, move, db, identity=None, generation=None, deadline=None):
    course = read(db, game_id, position_id, move, deadline=deadline)
    if request.args.get("download") == "1":
        if request.args.get("version") != course["version"]:
            abort(409)
        document = "\n\n".join(chapter["pgn"] for chapter in course["chapters"]) + "\n"
        document = finish(document, db, identity, generation, course, deadline)
        response = Response(
            document,
            mimetype="application/x-chess-pgn",
            headers={
                "Content-Disposition": 'attachment; filename="opening-revision-course.pgn"',
                "Cache-Control": "private, no-store",
            },
        )
        record(course["version"], list(enumerate(course["chapters"])), "download")
        return response
    download = url_for(
        "opening_experiments.course",
        game_id=game_id,
        position_id=position_id,
        move=move,
        download=1,
        version=course["version"],
        recommendation=request.args.get("recommendation"),
    )
    study = _study(course, game_id, position_id, move)
    page = render_template(
        "opening_revision_course.html",
        course=course,
        exposure_unavailable=database().compat32,
        study=study,
        download_url=download,
        board=board_rows(course["decision"]["fen"], course["decision"]["color"]),
    )

    page = finish(page, db, identity, generation, course, deadline)
    record(course["version"], list(enumerate(course["chapters"])), "served")
    return page
