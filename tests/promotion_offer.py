"""Exercise optional scheduled starts against the same real cards as Daily."""

from datetime import UTC, datetime, timedelta

from chess_coach.objective_worker import process
from chess_coach.plan_promotion import recommendation
from chess_coach.unified_session_events import show
from tests.promotion_forms import _clients, _clock, _forms, _get, _play, _post
from tests.promotion_offer_due import PAGE, _counts, _offer, _reopen, _start, _waiting
from tests.promotion_retry import _interrupted
from tests.test_objective_promotion import SUBJECT, setup_db


def _forced_setup(db, first, patch, at):
    # Both unassisted colors are required to unlock the two-move task.
    for second, color, move in ((1, "white", "a7a8n"), (2, "black", "a2a1n")):
        _clock(patch, at + timedelta(seconds=second))
        url = _post(first, "start", _offer(first, "direct-" + color))
        _play(first, url, move)
        assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    _clock(patch, at + timedelta(seconds=3))


def missed_reviews(tmp_path, patch):
    for move, hour, second in (("h1h2", 0, 0), ("h1g1", 12, 1), ("c6d6", 12, 4)):
        at = datetime(2026, 1, 1, hour, tzinfo=UTC)
        path = tmp_path / f"offer-{move}.sqlite"
        db = setup_db(path)
        _clock(patch, at)
        first, other = _clients(path, tmp_path)
        if move == "c6d6":
            _forced_setup(db, first, patch, at)
        _miss(db, first, other, patch, at + timedelta(seconds=second), move)
        db.close()


def _miss(db, first, other, patch, at, move):
    forced = move == "c6d6"
    key = "forced-white" if forced else "direct-white"
    cards = 3 if forced else 1
    stale, url = _start(db, first, other, key, cards)
    _clock(patch, at)
    answer = _play(other, url, move)
    if not forced:
        assert _post(first, "start", _offer(first, key)) == url
        assert process(db, SUBJECT)["outcomes"] == {"incorrect": 1}
    result = show(db, answer["attempt"], SUBJECT)["learning"]
    due = at + timedelta(minutes=1)
    assert result["rating"] == "again" and result["due"] == due.isoformat()
    _waiting(db, first, patch, stale, at, due, cards)
    fresh = _reopen(db, first, other, patch, url, result, cards, key)
    if move == "h1g1":
        _recovery(db, first, other, patch, fresh)


def _recovery(db, first, other, patch, fresh):
    # An assisted attempt leaves the card due. An interrupted review must
    # still resume for explicit completion, without spending the interval twice.
    (hint,) = _forms(_get(first, fresh), "hint")
    _post(first, "hint", hint)
    _play(first, fresh, "a7a8n")
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    _counts(db, 1, 2, 1, 2)
    retry = _post(other, "start", _offer(other, "direct-white"))
    assert retry != fresh
    _play(other, retry, "h1g1")
    with _interrupted(patch):
        assert process(db, SUBJECT)["outcomes"] == {"incorrect": 1}
    assert _post(first, "start", _offer(first, "direct-white")) == retry
    _counts(db, 1, 3, 1, 2)
    (form,) = _forms(_get(first, retry), "complete-learning")
    assert _post(first, "complete-learning", form) == retry
    _counts(db, 1, 3, 2, 3)
    _uncertain(db, first, patch, fresh)


def _uncertain(db, first, patch, fresh):
    # Keep the pending learner separate from a new owner of the same task.
    assert not recommendation(db, SUBJECT)["learning_available"]
    assert recommendation(db, "other_learner")["learning_available"]
    with patch.context() as compat:
        compat.setattr(db, "compat32", True)
        result = recommendation(db, SUBJECT)
        assert not result["learning_available"] and "review_due" not in result
    _schedule_times(db, first, fresh)


def _schedule_times(db, first, fresh):
    # Never infer a one-minute wait from the outcome. Only a checked,
    # timezone-aware, strictly increasing interval can supply the timestamp.
    db.connection.execute("UPDATE training_items SET due='2026-01-02T14:13:12.123456+02:00'")
    db.connection.commit()
    assert "2026-01-02 12:13:12.123456 UTC" in _get(first, PAGE)
    assert "2026-01-02 12:13:12.123456 UTC" in _get(first, fresh)
    for value in ("bad", "2026-01-02T12:00:00", "2025-12-01T00:00:00+00:00"):
        db.connection.execute("UPDATE training_items SET due=?", (value,))
        db.connection.commit()
        page = _get(first, PAGE)
        (form,) = _forms(page, "start")
        assert "training" not in form and "verify your review schedule" in page
        assert "available at" not in page
        # The same bad clock must also hide the retry on the older assisted result.
        _unknown_retry(_get(first, fresh))


def _unknown_retry(page):
    assert "verify your review schedule" in page and "available at" not in page
    assert "Retry without assistance" not in page and not list(_forms(page, "start"))
