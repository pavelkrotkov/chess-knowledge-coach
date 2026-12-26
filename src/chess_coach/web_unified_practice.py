"""Private direct-prompt practice with optional qualified mate scheduling."""

import secrets

from flask import (
    current_app,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .objective_pawn_continue import append_reply as append_pawn_reply
from .objective_promotion_continue import append_reply as append_promotion_reply
from .objective_short_history import append_reply
from .unified_fork_schedule import ForkUnavailable
from .unified_promotion_turn import browser_event, retry_offer
from .unified_session_events import show
from .unified_sessions import start
from .web_board import board_rows
from .web_db import database
from .web_defense_history import unified_practice
from .web_opening_launch import options as opening_options
from .web_opening_launch import start_error
from .web_practice_history import selected_step, unified_history
from .web_unified_identity import form_identity, route_identity, unpack
from .web_unified_training import item_id as training_item_id
from .web_unified_training import signed_fork_snapshot, snapshot
from .web_unified_unavailable import unavailable

unified_practice.url_defaults(route_identity)
unified_practice.app_template_filter()(signed_fork_snapshot)


@unified_practice.post("/unified/start")
def begin():
    attempt = secrets.token_urlsafe(24)
    try:
        token = request.form.get("prerequisite_token")
        options = {"diagnostic": token} if token else {}
        started = start(
            database(),
            attempt_id=attempt,
            subject=current_app.config["SUBJECT"],
            source_type=request.form.get("source_type", ""),
            version=request.form.get("version", ""),
            key=request.form.get("key", ""),
            goal=request.form.get("goal") or None,
            training=request.form.get("training") == "1",
            item_id=training_item_id(),
            expected_snapshot=snapshot(),
            defense_cursor=request.form.get("defense_cursor"),
            window_offer=request.form.get("window_offer") or None,
            **opening_options(),
            **options,
        )
        # A competing start may already own the card. Redirect to that exact session.
        attempt = started["attempt_id"]
    except ForkUnavailable as error:
        return render_template("error.html", message=str(error)), 400
    except ValueError:
        return start_error()
    session["unified_attempt"] = attempt
    return redirect(url_for("unified_practice.show_page", attempt=attempt), code=303)


@unified_practice.get("/unified/<attempt>")
@unified_practice.get("/unified/by-id/<encoded>")
def show_page(attempt=None, encoded=None):
    if encoded is not None:
        attempt = unpack(encoded)
    try:
        state = show(
            database(),
            attempt,
            current_app.config["SUBJECT"],
            previous_cursor=request.args.get("previous"),
        )
        steps = unified_history(database(), attempt, current_app.config["SUBJECT"])
        steps = append_reply(database(), attempt, current_app.config["SUBJECT"], steps)
        steps = append_pawn_reply(database(), attempt, current_app.config["SUBJECT"], steps)
        steps = append_promotion_reply(database(), attempt, current_app.config["SUBJECT"], steps)
        index = selected_step(steps, request.args.get("step"))
    except ValueError:
        return unavailable(database(), current_app.config["SUBJECT"], attempt)
    session["unified_attempt"] = attempt
    return render_template(
        "unified_practice.html",
        state=state,
        attempt_field=form_identity(attempt),
        board=board_rows(steps[index]["fen"], state["learner_color"]),
        steps=steps,
        step=index,
        at_current=index == len(steps) - 1,
        board_label="Chess position; learner plays " + state["learner_color"] + " at the bottom",
        event=browser_event(state),
        promotion_retry=retry_offer(database(), current_app.config["SUBJECT"], state),
        notice=session.pop("unified_notice", None),
    )
