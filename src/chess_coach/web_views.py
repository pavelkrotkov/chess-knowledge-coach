"""Read status and evidence and record explicit human reviews."""

from flask import Blueprint, abort, current_app, redirect, render_template, request, url_for

from .capabilities import capability_report
from .competency_coverage import competency_report
from .curriculum import daily_plan
from .decision_inspection import inspect_decision
from .deep_selection_views import list_selections, show_selection
from .evidence_review import inspect_evidence, list_evidence, review_evidence
from .lesson_decision import lessons as decision_lessons
from .named_structure_report import structure_report
from .named_structure_source import source_position
from .named_structures import VERSION, VERSIONS
from .pawn_structure_source import current_lesson
from .pipeline_status import pipeline_status
from .plan_page import render as render_plan
from .puzzle_snapshot_state import statuses
from .web_board import board_rows
from .web_db import database
from .web_evidence_scope import page, require_visible
from .web_library import render_library
from .web_release import release_info

views = Blueprint("views", __name__)


@views.get("/")
def index():
    return render_template(
        "status.html",
        status=pipeline_status(database(), current_app.config["SUBJECT"], include_stages=False),
        release=release_info(),
        acquisitions=statuses(current_app.config["PROJECT_ROOT"])
        if current_app.config["PROJECT_ROOT"]
        else [],
    )


@views.get("/evidence")
def evidence_list():
    try:
        after = int(request.args.get("after", "0"))
        rows = list_evidence(database(), after_id=after, limit=100)
    except ValueError:
        abort(400)
    # Filter private defense evidence without changing the page cursor.
    return page(rows)


@views.get("/evidence/<int:evidence_id>")
def evidence_detail(evidence_id: int):
    from .related_fork_prevention_display import render_evidence

    try:
        require_visible(database(), evidence_id)
        evidence = inspect_evidence(database(), evidence_id)
    except ValueError:
        abort(404)
    from .material_created_exposure import explain as created_exposure
    from .objective_pin_slide_display import available as slide_available

    evidence["created_material_exposure"] = created_exposure(
        database(), evidence, current_app.config["SUBJECT"]
    )
    evidence["pin_slide_available"] = slide_available(
        database(), evidence, current_app.config["SUBJECT"]
    )
    return render_evidence(evidence)


@views.post("/evidence/<int:evidence_id>/review")
def evidence_review(evidence_id: int):
    try:
        require_visible(database(), evidence_id)
        review_evidence(
            database(),
            evidence_id,
            decision=request.form.get("decision", ""),
            actor=current_app.config["ACTOR"],
        )
    except ValueError:
        abort(400)
    return redirect(url_for("views.evidence_detail", evidence_id=evidence_id), code=303)


@views.get("/plan")
def plan():
    return render_plan(daily_plan)


@views.get("/capabilities")
def capabilities():
    return render_template("capabilities.html", report=capability_report())


@views.get("/decisions/<int:position_id>")
def decision_detail(position_id: int):
    try:
        run_id = request.args.get("run_id")
        result = inspect_decision(
            database(),
            position_id,
            run_id=int(run_id) if run_id else None,
            learner=current_app.config["SUBJECT"],
        )
    except ValueError:
        abort(404)
    return render_template(
        "decision.html",
        decision=result,
        board=board_rows(result["decision_fen"]),
        pawn_lesson=current_lesson(database(), position_id, current_app.config["SUBJECT"]),
        lessons=decision_lessons(database(), current_app.config["SUBJECT"], position_id),
    )


@views.get("/competencies")
def competencies():
    return render_template("competencies.html", report=competency_report())


@views.get("/deep-selections")
def deep_selections():
    return render_template(
        "deep_selections.html",
        selections=list_selections(database(), current_app.config["SUBJECT"]),
    )


@views.get("/deep-selections/<int:game_id>")
def deep_selection_detail(game_id: int):
    try:
        selection_id = request.args.get("selection")
        result = show_selection(
            database(),
            game_id,
            current_app.config["SUBJECT"],
            selection_id=int(selection_id) if selection_id else None,
        )
    except ValueError:
        abort(404)
    return render_template("deep_selection.html", selection=result)


@views.get("/library")
def library():
    return render_library()


@views.get("/structures")
def structures():
    version = request.args.get("version", VERSION)
    if version not in VERSIONS:
        abort(400)
    try:
        report = structure_report(database(), current_app.config["SUBJECT"], version=version)
    except ValueError:
        report = None
    return render_template("structures.html", report=report)


@views.get("/structures/positions/<int:position_id>")
def structure_position(position_id: int):
    try:
        position = source_position(database(), current_app.config["SUBJECT"], position_id)
    except ValueError:
        abort(404)
    return render_template(
        "structure_position.html", position=position, board=board_rows(position["fen"])
    )
