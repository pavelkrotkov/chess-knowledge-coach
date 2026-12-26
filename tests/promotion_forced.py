"""Exercise the proved continuation, stale root form and terminal notices."""

from datetime import timedelta

import chess
import pytest

from chess_coach.objective_worker import process
from chess_coach.unified_session_events import show
from tests.promotion_direct import _grade
from tests.promotion_forms import _clock, _daily, _forms, _get, _play, _post
from tests.test_objective_promotion import SUBJECT


def _forced_daily(db, first, second, patch, at):
    from chess_coach.unified_training_complete import complete

    # The verified root is still pending. Even a manual completion cannot
    # grade it until the learner answers the displayed defense.
    url = _post(first, "start", _daily(first, "forced-white"))
    (stale,) = _forms(_get(second, url), "move")
    root = _play(first, url, "a6a7")
    attempt = root["attempt"]
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    state = show(db, attempt, SUBJECT)
    assert state["learning"]["state"] == "pending" and state["promotion_continuation"]
    assert not db.connection.execute(
        "SELECT 1 FROM training_attempts WHERE item_id=?", (state["learning"]["item_id"],)
    ).fetchone()
    with pytest.raises(ValueError):
        complete(db, attempt, SUBJECT, event_id=root["event"])
    assert _post(second, "start", _daily(second, "forced-white")) == url
    page = _get(second, url)
    assert "Reply: h8g7" in page and "Play a legal promotion now" in page
    _check_reply(db, state, second, stale)
    (other,) = _forms(page, "move")
    _clock(patch, at + timedelta(seconds=4))
    final = _play(first, url, "a7a8n")
    _notice(first, url, True)
    _clock(patch, at + timedelta(seconds=5))
    _post(second, "move", other | {"move": "a7a8r"}, 400)
    assert chess.Board(show(db, attempt, SUBJECT)["fen"]).is_insufficient_material()
    assert _post(first, "move", final | {"move": "a7a8n"}) == url
    _grade(db, attempt, "unified_canonical_forced_promotion", at + timedelta(seconds=4))
    _forced_miss(db, second)


def _check_reply(db, state, second, stale):
    # This king move is legal on both boards. The earlier form must be
    # rejected before it can consume the continuation as a missed promotion.
    board = chess.Board("7k/8/P1K5/8/8/8/8/8 w - - 0 1")
    board.push_uci("a6a7")
    board.push_uci("h8g7")
    assert state["fen"] == board.fen()
    _resume_service(db, state)
    _post(second, "move", stale | {"move": "c6d6"}, 400)
    assert show(db, stale["attempt"], SUBJECT) == state


def _forced_miss(db, second):
    black = _post(second, "start", _daily(second, "forced-black"))
    _play(second, black, "a3a2")
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    assert "Reply: h1g1" in _get(second, black)
    missed = _play(second, black, "c3d3")
    _notice(second, black, False)
    assert show(db, missed["attempt"], SUBJECT)["learning"]["rating"] == "again"


def _notice(client, url, success):
    first, reload = _get(client, url), _get(client, url)
    notice = (
        "The promotion objective was met."
        if success
        else "This move did not meet the promotion objective."
    )
    assert notice in first and notice not in reload
    for page in (first, reload):
        assert "checkmate" not in page.lower() and "you win" not in page.lower()
        assert (
            "promotion objective was completed" if success else "did not promote a pawn"
        ) in page


def _resume_service(db, state):
    from chess_coach.unified_sessions import start
    from tests.test_objective_promotion import VERSION

    # Browser redirects can hide a wrong service response. Both the original
    # ID and a fresh ID must return the proved board without an extra session.
    for attempt in (state["attempt_id"], "competing-start"):
        resumed = start(
            db,
            attempt_id=attempt,
            subject=SUBJECT,
            source_type="public",
            version=VERSION,
            key="forced-white",
            training=True,
        )
        assert resumed == state
    assert not db.connection.execute(
        "SELECT 1 FROM unified_sessions WHERE attempt_id='competing-start'"
    ).fetchone()
