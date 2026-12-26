"""Verify the first receipt and the exact due boundary under a different goal."""

import re
from datetime import datetime, timedelta

import pytest

from chess_coach.objective_worker import process
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import START, Clock, count, forms, get, play, post
from tests.fork_execution_support import LIBRARY, T, _forms, _launch, _scheduled, _state
from tests.fork_import_games import SUBJECT

MATE = "/plan?minutes=10&goal=mate"
REVIEW = "Start scheduled fork review"


def choice(page, label, *, first=False):
    # Pick the visible button before reading any of its form fields.
    starts = re.findall(f'<form method="post" action="{START}">.*?</form>', page, re.S)
    (selected,) = [form for form in starts if f"<button>{label}</button>" in form]
    if first:
        assert starts[0] == selected
    (fields,) = forms(selected, START)
    return fields


def answer(db, client, url):
    Clock.at += timedelta(seconds=1)
    attempt = play(client, url, "b5c7")["attempt"]
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    return attempt


def review(db, client, attempt, key):
    receipt = complete(db, attempt, SUBJECT)
    due = datetime.fromisoformat(receipt["due"])
    assert receipt["rating"] == "good" and due == T.replace(microsecond=0, minute=10, second=1)
    before = _state(db)
    assert [len(rows) for rows in before] == [1, 1, 1, 1, 3, 1, 1]
    assert not _forms(client, LIBRARY)
    with pytest.raises(ValueError, match="another import"):
        _launch(db, "copy", key=str(key))
    assert count(db, "unified_sessions") == 1
    scheduled = _due(db, client, due, receipt, before)
    assert complete(db, attempt, SUBJECT) == receipt
    item = receipt["item_id"]
    enrolled = {(attempt, "1", item), (scheduled, "1", item)}
    assert len(enrolled) == 2 and _sessions(db) == enrolled
    rehearsal = _rehearse(db, client, key)
    assert count(db, "unified_sessions") == 3
    assert _sessions(db) == enrolled | {(rehearsal, str(key), None)}


def _sessions(db):
    rows = db.connection.execute(
        """SELECT s.attempt_id, s.source_key, e.item_id FROM unified_sessions s
        LEFT JOIN unified_training_enrollments e USING (attempt_id)"""
    )
    return {tuple(row) for row in rows}


def _due(db, client, due, receipt, before):
    # Both views must follow the original card, right down to the
    # microsecond. Submit both forms to check the shared review attempt.
    Clock.at = due - timedelta(microseconds=1)
    early = get(client, LIBRARY)
    assert not _forms(client, MATE) and not _scheduled(early)
    assert REVIEW not in early
    Clock.at = due
    (daily,) = _forms(client, MATE)
    page = get(client, LIBRARY)
    library = choice(page, REVIEW, first=True)
    assert _scheduled(page) == [library] and library["training"] == "1"
    practice = choice(page, "Practice this fork (no schedule change)")
    assert practice["key"] == library["key"] and "training" not in practice
    assert daily["item_id"] == str(receipt["item_id"])
    assert daily["key"] == library["key"] == "1"
    assert before == _state(db)
    url = post(client, START, daily)
    assert post(client, START, library) == url
    assert count(db, "unified_sessions") == count(db, "unified_training_enrollments") == 2
    started = _sessions(db)
    attempt = answer(db, client, url)
    assert _sessions(db) == started
    assert count(db, "training_items") == 1 and count(db, "training_attempts") == 2
    return attempt


def _rehearse(db, client, key):
    # The copy can still be played without a grade or an enrollment.
    before = _state(db)[:4]
    form = choice(get(client, LIBRARY), "Practice this copy (no schedule change)")
    assert form["key"] == str(key) and "training" not in form
    attempt = play(client, post(client, START, form), "b5c7")["attempt"]
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    assert _state(db)[:4] == before
    assert [len(rows) for rows in _state(db)] == [1, 2, 2, 2, 4, 3, 3]
    return attempt
