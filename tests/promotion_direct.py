"""Check competing immediate promotion starts and the recorded schedule."""

from datetime import timedelta

import chess
import pytest

from chess_coach.objective_worker import process
from chess_coach.unified_session_events import show, submit
from tests.promotion_forms import _clock, _daily, _forms, _get, _play, _post
from tests.test_objective_promotion import SUBJECT


def _direct_daily(db, first, second, patch, at):
    # A pre-enrollment offer expires when the curriculum revision changes.
    # A fresh offer for the same item must reach the existing board.
    form = _daily(first, "direct-white")
    stale = _daily(second, "direct-white")
    _post(first, "start", form | {"key": "direct-black"}, 400)
    url = _post(first, "start", form)
    _post(second, "start", stale, 400)
    assert _post(second, "start", _daily(second, "direct-white")) == url
    (other,) = _forms(_get(second, url), "move")
    attempt = other["attempt"]
    answer = _queue_direct(db, first, second, url, other, patch, at)
    immediate = _grade(db, attempt, "unified_canonical_promotion", at + timedelta(seconds=2))
    assert _post(first, "move", answer | {"move": "a7a8n"}) == url
    _post(first, "move", answer | {"move": "a7a8r"}, 400)
    with pytest.raises(ValueError):
        submit(db, attempt, "other", event_id="foreign", move="a7a8r")
    _post(first, "start", form, 400)
    black = _post(first, "start", _daily(first, "direct-black"))
    _play(first, black, "a2a1r")
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    return attempt, immediate


def _queue_direct(db, first, second, url, other, patch, at):
    attempt = other["attempt"]
    _clock(patch, at + timedelta(seconds=2))
    answer = _play(first, url, "a7a8n")
    _clock(patch, at + timedelta(seconds=3))
    assert _post(second, "start", _daily(second, "direct-white")) == url
    assert "Verification queued" in _get(second, url)
    _post(second, "move", other | {"move": "a7a8r"}, 400)
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    assert chess.Board(show(db, attempt, SUBJECT)["fen"]).is_insufficient_material()
    return answer


def _grade(db, attempt, source, at):
    learning = show(db, attempt, SUBJECT)["learning"]
    assert (
        learning["rating"] == "good" and learning["due"] == (at + timedelta(minutes=10)).isoformat()
    )
    # Check storage independently of the status returned by the browser.
    # An interrupted review must not leave an orphaned evidence mapping.
    assert (
        db.connection.execute(
            "SELECT count(*) FROM evidence_mappings WHERE source_provenance='training_attempt'"
        ).fetchone()[0]
        == db.connection.execute("SELECT count(*) FROM training_attempts").fetchone()[0]
    )
    rows = db.connection.execute(
        """SELECT t.reviewed_at,i.last_review,i.due,i.source_type,e.subject,e.id
        FROM training_items i JOIN training_attempts t ON t.item_id=i.id
        JOIN unified_training_completions c ON c.training_attempt_id=t.id
        JOIN evidence_mappings e ON e.id=c.evidence_id WHERE i.id=?""",
        (learning["item_id"],),
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (at.isoformat(), at.isoformat(), learning["due"], source, SUBJECT, learning["evidence_id"])
    ]
    return learning
