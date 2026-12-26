"""Follow an assisted result across the next unassisted review."""

from datetime import UTC, datetime, timedelta

from chess_coach.objective_worker import process
from chess_coach.unified_session_events import show
from tests.promotion_forms import _clients, _clock, _forms, _get, _play, _post
from tests.promotion_offer import _forced_setup
from tests.promotion_offer_due import _offer, _start
from tests.promotion_receipt_due import _boundary
from tests.test_objective_promotion import SUBJECT, setup_db


def assisted_reviews(tmp_path, patch):
    for forced in (False, True):
        path = tmp_path / f"receipt-{forced}.sqlite"
        db = setup_db(path)
        at = datetime(2026, 1, 1, 12, tzinfo=UTC)
        _clock(patch, at)
        first, other = _clients(path, tmp_path)
        if forced:
            _forced_setup(db, first, patch, at)
        _assisted_review(db, first, other, patch, at, forced)
        db.close()


def _assisted_review(db, first, other, patch, at, forced):
    key = "forced-white" if forced else "direct-white"
    _, url = _start(db, first, other, key, 3 if forced else 1)
    if not forced:
        # First spend the initial interval. The assisted receipt will retain
        # this first due time, even when the next review changes the card.
        _clock(patch, at + timedelta(seconds=1))
        _play(first, url, "h1g1")
        assert process(db, SUBJECT)["outcomes"] == {"incorrect": 1}
        _clock(patch, at + timedelta(seconds=61))
        url = _post(first, "start", _offer(first, key))
    # Keep this exact form, including the first client's CSRF and item binding,
    # for the stale submissions after the second client spends the interval.
    attempt, receipt = _assist(db, first, url, forced)
    (stale,) = _forms(_get(first, url), "start")
    assert stale["item_id"] == str(receipt["item_id"])
    retry = _post(first, "start", stale)
    assert retry != url and _post(other, "start", _offer(other, key)) == retry
    due = _miss(db, other, patch, at, retry, forced)
    _boundary(db, first, other, patch, url, retry, stale, due, forced)
    assert show(db, attempt, SUBJECT)["learning"] == receipt


def _assist(db, first, url, forced):
    (hint,) = _forms(_get(first, url), "hint")
    _post(first, "hint", hint)
    fields = _play(first, url, "a7a8r" if forced else "a7a8n")
    if not forced:
        assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    attempt = fields["attempt"]
    receipt = show(db, attempt, SUBJECT)["learning"]
    assert receipt["assistance"] == "assisted" and receipt["evidence_id"] is None
    return attempt, receipt


def _miss(db, client, patch, at, retry, forced):
    if forced:
        _play(client, retry, "a6a7")
        assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
        _clock(patch, at + timedelta(seconds=4))
    answer = _play(client, retry, "c6d6" if forced else "h1g1")
    if not forced:
        assert process(db, SUBJECT)["outcomes"] == {"incorrect": 1}
    result = show(db, answer["attempt"], SUBJECT)["learning"]
    due = at + timedelta(seconds=64 if forced else 121)
    assert result["rating"] == "again" and result["due"] == due.isoformat()
    return due
