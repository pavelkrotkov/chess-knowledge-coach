"""Recover interrupted grading and retry unresolved or assisted continuations."""

from contextlib import contextmanager
from datetime import datetime, timedelta

from chess_coach.objective_worker import process
from chess_coach.unified_session_events import show
from tests.promotion_direct import _grade
from tests.promotion_forms import _clock, _daily, _forms, _get, _play, _post
from tests.test_objective_promotion import SUBJECT


def _interrupt(db, patch):
    # Both correct and incorrect verdicts can survive an interrupted save.
    with _interrupted(patch):
        assert process(db, SUBJECT)["outcomes"] == {"correct": 1}


@contextmanager
def _interrupted(patch):
    # Interrupt between the evidence insert and the schedule write.
    # The verifier result must survive the learning transaction rollback.
    with patch.context() as interrupted:

        def fail(*args, **kwargs):
            raise RuntimeError("interrupted")

        interrupted.setattr(
            "chess_coach.unified_capture_completion.review_item_in_transaction", fail
        )
        yield


def _retry_grade(db, second, url, attempt, answer, immediate):
    due = datetime.fromisoformat(immediate["due"])
    item = immediate["item_id"]
    assert show(db, answer["attempt"], SUBJECT)["learning"]["state"] == "pending"
    assert _post(second, "start", _daily(second, "direct-white")) == url
    assert (
        _grade(db, attempt, "unified_canonical_promotion", due - timedelta(minutes=10)) == immediate
    )
    (retry,) = _forms(_get(second, url), "complete-learning")
    assert _post(second, "complete-learning", retry) == url
    assert _post(second, "complete-learning", retry) == url
    _historical(db, attempt, immediate)
    _second_grade(db, answer, item, due)


def _historical(db, attempt, immediate):
    from chess_coach.unified_training_complete import complete

    assert complete(db, attempt, SUBJECT) == {k: v for k, v in immediate.items() if k != "state"}
    assert show(db, attempt, SUBJECT)["learning"] == immediate


def _second_grade(db, answer, item, due):
    assert (
        show(db, answer["attempt"], SUBJECT)["learning"]["due"]
        == (due + timedelta(days=2)).isoformat()
    )
    assert (
        db.connection.execute(
            "SELECT count(*) FROM training_attempts WHERE item_id=?", (item,)
        ).fetchone()[0]
        == 2
    )


def _forced_retry(db, first, second, patch, due):
    from chess_coach.objective_publication import cancel

    _clock(patch, due - timedelta(microseconds=1))
    assert not any(f.get("key") == "forced-white" for f in _forms(_get(first, "/plan"), "start"))
    _clock(patch, due)
    form = _daily(first, "forced-white")
    url = _post(first, "start", form)
    initial = _play(first, url, "a6a7")
    cancel(db, SUBJECT, initial["attempt"], initial["event"])
    assert "ungraded" in _get(first, url)
    # Cancellation and late help each allow a clean retry without a grade.
    # Both clients must see the same assistance history up to completion.
    _late_help(db, first, second, url, due, form)


def _late_help(db, first, second, url, due, form):
    retry = _post(first, "start", _daily(first, "forced-white"))
    assert retry != url
    _play(first, retry, "a6a7")
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    (hint,) = _forms(_get(first, retry), "hint")
    _post(first, "hint", hint)
    assert _post(second, "start", _daily(second, "forced-white")) == retry
    answer = _play(second, retry, "a7a8r")
    state = show(db, answer["attempt"], SUBJECT)
    assert state["hints_used"] == 1 and state["learning"]["assistance"] == "assisted"
    assert state["learning"]["evidence_id"] is None and state["learning"]["due"] == due.isoformat()
    _clean(db, second, retry, form, due)


def _clean(db, second, retry, form, due):
    clean = _post(second, "start", _daily(second, "forced-white"))
    assert clean != retry
    _play(second, clean, "a6a7")
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    final = _play(second, clean, "a7a8r")
    result = show(db, final["attempt"], SUBJECT)["learning"]
    assert result["rating"] == "good" and str(result["item_id"]) == form["item_id"]
    assert result["due"] == (due + timedelta(days=2)).isoformat()
