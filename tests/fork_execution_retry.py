"""Exercise cancellation, timeouts, assistance and exact retry ownership."""

from datetime import timedelta
from time import monotonic

import pytest

from chess_coach import training, unified_fork_history
from chess_coach.objective_publication import cancel, publish
from chess_coach.objective_verify import compute, unresolved
from chess_coach.objective_worker import process
from chess_coach.unified_session_events import reveal, submit
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import START, browser, count, forms, get
from tests.fork_execution_support import T, _counts, _launch, _schedule, _state
from tests.objective_fork_support import SUBJECT


def _retry(db):
    _launch(db, "unresolved")
    before = _schedule(db)
    _capacity(db, active=True)
    submit(db, "unresolved", SUBJECT, event_id="answer", move="f6g5")
    assert process(db, SUBJECT)["outcomes"] == {"unresolved": 1}
    _capacity(db, active=False)
    _cancel_and_timeout(db)
    _help(db)
    assert before == _schedule(db)
    _case_variant(db)


def _capacity(db, *, active):
    # The unresolved result releases the attempt. The very same history
    # then needs a new enrollment, which cannot fit at either limit.
    for limit in ("MAX_ATTEMPTS", "MAX_ROWS"):
        with pytest.MonkeyPatch.context() as full:
            full.setattr(unified_fork_history, limit, 1)
            if active:
                resumed = _launch(db, "fresh")
                assert (resumed["attempt_id"], resumed["scheduled_action"]) == (
                    "unresolved",
                    "resume",
                )
            else:
                with pytest.raises(ValueError, match="reconciliation"):
                    _launch(db, "fresh")
            _counts(db, 1, 0)


def _grade_capacity(db):
    # An unrelated review can take the last slot after enrollment.
    _launch(db, "original")
    other = training.create_training_item(
        db, source_type="other", source_ref="fixture", skill="other", operation="execute"
    )
    training.review_item(db, other, "good", reviewed_at=T)
    with pytest.MonkeyPatch.context() as full:
        full.setattr(unified_fork_history, "MAX_ROWS", 1)
        before = _state(db)
        for attempt in ("original", "fresh"):
            assert _launch(db, attempt)["attempt_id"] == "original"
        assert _state(db) == before
        submit(db, "original", SUBJECT, event_id="answer", move="b5c7")
        assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
        _refused(db, before)
        full.setattr(unified_fork_history, "MAX_ROWS", 2)
        _last_grade(db)


def _refused(db, before):
    # Verification survives, but neither the worker nor manual recovery
    # may commit a grade beyond the last readable row.
    assert _state(db)[:5] == before[:5]
    assert _launch(db, "fresh")["scheduled_action"] == "recover"
    with pytest.raises(ValueError, match="reconciliation"):
        complete(db, "original", SUBJECT)
    assert _state(db)[:5] == before[:5]
    assert count(db, "unified_sessions") == count(db, "objective_results") == 1


def _last_grade(db):
    # With one slot available, recovery can fill it exactly once.
    # The saved receipt must still replay against the now-full table.
    receipt = complete(db, "original", SUBJECT)
    assert receipt["rating"] == "good"
    saved = _state(db)
    assert [len(rows) for rows in saved] == [2, 2, 1, 1, 2, 1, 1]
    assert complete(db, "original", SUBJECT) == receipt
    assert _state(db) == saved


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
    # Both enrollment limits are full, but there is still room for a grade.
    with pytest.MonkeyPatch.context() as full:
        full.setattr(unified_fork_history, "MAX_ROWS", 5)
        full.setattr(unified_fork_history, "MAX_ATTEMPTS", 5)
        assert complete(db, "retry", SUBJECT.upper())["rating"] == "good"
    _counts(db, 5, 1, 1)
    assert _schedule(db) == ("learning", 1, (T + timedelta(minutes=10)).isoformat(), T.isoformat())
