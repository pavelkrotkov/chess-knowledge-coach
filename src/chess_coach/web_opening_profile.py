"""Show ordered public geometry samples for one current owned decision."""

import time

from flask import Blueprint, abort, current_app, render_template, request

from .opening_decision import inspect
from .opening_explore_comparison import comparison
from .opening_profile_source import deadline as profile_deadline
from .opening_profile_source import profile
from .opening_profile_web_options import options as _reference_options
from .opening_public_proof_read import lookup as prepared_proof
from .opening_public_skewer_prevention_output import page as checked_page
from .web_db import database

opening_profiles = Blueprint("opening_profiles", __name__)


def _alternative(items, selected):
    if selected is None:
        return items[0] if items else None
    alternative = next((item for item in items if item["uci"] == selected), None)
    if alternative is None:
        abort(404)
    return alternative


@opening_profiles.get("/repertoire/games/<int:game_id>/openings/<int:position_id>/profile")
def show(game_id: int, position_id: int):
    if request.args.get("comparison") == "integrated":
        deadline = time.monotonic() + 12
        from .opening_integrated_web import show as integrated_show

        return integrated_show(game_id, position_id, deadline=deadline)
    db = database()
    version = db.connection.execute("PRAGMA data_version").fetchone()[0]
    selected = request.args.get("alternative")
    try:
        decision = inspect(
            db, game_id, position_id, current_app.config["SUBJECT"], alternative=selected
        )
    except ValueError:
        abort(404)
    root, subject = current_app.config["PROJECT_ROOT"], current_app.config["SUBJECT"]
    reference, fork_window, proof_kind = _reference_options()
    deadline = profile_deadline(reference)
    played = profile(db, root, subject, decision, decision["played_uci"], reference, deadline)
    items = decision["catalog"]["items"]
    alternative = _alternative(items, selected)
    other = (
        profile(db, root, subject, decision, alternative["uci"], reference, deadline)
        if alternative
        else None
    )
    measured = comparison(db, root, subject, decision, alternative) if alternative else None
    # This request reads a prior preparation; it never runs the capture judge.
    prepared = (
        prepared_proof(
            db,
            root,
            subject,
            game_id,
            position_id,
            alternative["uci"],
            deadline,
            fork_window=fork_window,
            proof_kind=proof_kind,
        )
        if alternative and reference == "recent"
        else None
    )
    if db.connection.execute("PRAGMA data_version").fetchone()[0] != version:
        abort(409)
    page = render_template(
        "opening_profile.html",
        decision=decision,
        played=played,
        alternative=alternative,
        selected=selected is not None,
        other=other,
        measured=measured,
        prepared=prepared,
        reference=reference,
        fork_window=fork_window,
        proof_kind=proof_kind,
    )
    return checked_page(page, proof_kind, deadline, db, version)
