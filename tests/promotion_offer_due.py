"""Check the read-only wait, exact reopening and stored grade totals."""

from datetime import datetime, timedelta

from chess_coach.objective_worker import process
from chess_coach.unified_session_events import show
from tests.promotion_forms import _clock, _forms, _get, _play, _post
from tests.test_objective_promotion import SUBJECT, VERSION

PAGE = "/plan/promotion"


def _offer(client, key):
    ordinary, scheduled = _forms(_get(client, PAGE), "start")
    assert scheduled == ordinary | {"training": "1"}
    assert scheduled["version"] == VERSION and scheduled["key"] == key
    return scheduled


def _counts(db, cards, enrollments, grades, receipts):
    # The forced root and rehearsal create neither a grade nor a receipt.
    row = db.connection.execute(
        """SELECT (SELECT count(*) FROM training_items),
        (SELECT count(*) FROM unified_training_enrollments),
        (SELECT count(*) FROM training_attempts),
        (SELECT count(*) FROM unified_training_completions),
        (SELECT count(*) FROM evidence_mappings WHERE source_provenance='training_attempt')"""
    ).fetchone()
    assert tuple(row) == (cards, enrollments, grades, receipts, grades)


def _start(db, first, other, key, cards):
    # A new browser session must reach the same board, both before play
    # and after the worker has proved the forced reply. Neither is a grade.
    stale = _offer(first, key)
    url = _post(first, "start", stale)
    assert _post(other, "start", _offer(other, key)) == url
    if key == "forced-white":
        _play(first, url, "a6a7")
        assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
        assert _post(other, "start", _offer(other, key)) == url
        assert "Reply: h8g7" in _get(other, url)
    _counts(db, cards, cards, cards - 1, cards - 1)
    return stale, url


def _waiting(db, first, patch, stale, at, due, cards):
    key = stale["key"]
    # The midnight control also checks the first second after a miss.
    for instant in (at, at + timedelta(seconds=1), due - timedelta(microseconds=1)):
        _clock(patch, instant)
        version = db.connection.execute("PRAGMA data_version").fetchone()[0]
        page = _get(first, PAGE)
        (ordinary,) = _forms(page, "start")
        assert "training" not in ordinary and ordinary["key"] == key
        assert f"{due:%Y-%m-%d %H:%M:%S} UTC" in page
        assert db.connection.execute("PRAGMA data_version").fetchone()[0] == version
        _plans(first, key, False)
        _post(first, "start", stale, 400)
        _counts(db, cards, cards, cards, cards)
    rehearsal = _post(first, "start", ordinary)
    (fields,) = _forms(_get(first, rehearsal), "move")
    assert "learning" not in show(db, fields["attempt"], SUBJECT)
    _counts(db, cards, cards, cards, cards)


def _plans(first, key, due):
    # Filtering must drop only this card. In particular the forced Black
    # prompt is still eligible while forced White waits for review.
    for path in ("/plan", "/plan?goal=promotion&minutes=10"):
        forms = _forms(_get(first, path), "start")
        keys = [f["key"] for f in forms if f.get("version") == VERSION]
        assert (key in keys) == due, (path, keys)
        if not due and key == "forced-white":
            assert keys == ["forced-black"]


def _reopen(db, first, other, patch, url, result, cards, key):
    _clock(patch, datetime.fromisoformat(result["due"]))
    _plans(first, key, True)
    fresh = _post(first, "start", _offer(first, key))
    assert fresh != url and _post(other, "start", _offer(other, key)) == fresh
    (fields,) = _forms(_get(first, fresh), "move")
    assert show(db, fields["attempt"], SUBJECT)["learning"]["item_id"] == result["item_id"]
    _counts(db, cards, cards + 1, cards, cards)
    return fresh
