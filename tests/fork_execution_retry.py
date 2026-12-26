"""Exercise cancellation, timeouts, assistance and exact retry ownership."""

from datetime import timedelta
from time import monotonic

import pytest

from chess_coach.objective_publication import cancel, publish
from chess_coach.objective_verify import compute, unresolved
from chess_coach.objective_worker import process
from chess_coach.unified_session_events import reveal, submit
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import START, browser, forms, get
from tests.fork_execution_support import T, _counts, _launch, _schedule
from tests.objective_fork_support import SUBJECT


def _retry(db):
    _launch(db, "unresolved")
    before = _schedule(db)
    submit(db, "unresolved", SUBJECT, event_id="answer", move="f6g5")
    assert process(db, SUBJECT)["outcomes"] == {"unresolved": 1}
    _cancel_and_timeout(db)
    _help(db)
    assert before == _schedule(db)
    _case_variant(db)


def _cancel_and_timeout(db):
    # A late correct computation cannot override an explicit cancellation.
    _launch(db, "cancel")
    submit(db, "cancel", SUBJECT, event_id="answer", move="b5c7")
    request = db.connection.execute(
        "SELECT * FROM objective_requests WHERE attempt_id='cancel'"
    ).fetchone()
    computed = compute(db, request, monotonic)
    assert computed["status"] == "correct"
    assert cancel(db, SUBJECT, "cancel", "answer")["reason"] == "cancelled"
    assert publish(db, request, computed)["reason"] == "cancelled"
    _launch(db, "timeout")
    submit(db, "timeout", SUBJECT, event_id="answer", move="b5d6")

    def timed_out(db, request, clock, **kw):
        return unresolved(request, "timeout")

    assert process(db, SUBJECT, verifier=timed_out)["outcomes"] == {"unresolved": 1}


def _help(db):
    # Neither an assisted success nor independent practice advances the card.
    _launch(db, "help")
    reveal(db, "help", SUBJECT, event_id="hint")
    submit(db, "help", SUBJECT, event_id="answer", move="b5c7")
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    assert complete(db, "help", SUBJECT)["rating"] is None
    client = browser(db, SUBJECT)
    (retry,) = forms(get(client, "/unified/help"), START)
    assert retry["snapshot"] and retry["item_id"] == "1"
    _launch(db, "independent", training=False)
    submit(db, "independent", SUBJECT, event_id="answer", move="b5d6")
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    _counts(db, 4, 0, 1)


def _case_variant(db):
    # A new session can use another spelling, but the old spelling cannot
    # submit to it or claim the completed receipt.
    _launch(db, "retry", subject=SUBJECT.upper())
    with pytest.raises(ValueError):
        submit(db, "retry", SUBJECT, event_id="answer", move="b5d6")
    submit(db, "retry", SUBJECT.upper(), event_id="answer", move="b5d6")
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    with pytest.raises(ValueError):
        complete(db, "retry", SUBJECT)
    assert complete(db, "retry", SUBJECT.upper())["rating"] == "good"
    _counts(db, 5, 1, 1)
    assert _schedule(db) == ("learning", 1, (T + timedelta(minutes=10)).isoformat(), T.isoformat())
