"""Verify the first receipt and the exact due boundary under a different goal."""

from datetime import datetime, timedelta

import pytest

from chess_coach.objective_worker import process
from chess_coach.unified_session_events import submit
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import START, Clock, count, play, post
from tests.fork_execution_support import LIBRARY, T, _forms, _launch, _state
from tests.fork_import_games import SUBJECT

MATE = "/plan?minutes=10&goal=mate"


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
    _due(db, client, due, receipt, before)
    assert complete(db, attempt, SUBJECT) == receipt
    _rehearse(db, key)


def _due(db, client, due, receipt, before):
    # Both views must follow the original card, right down to the
    # microsecond. Submit both forms to check the shared review attempt.
    Clock.at = due - timedelta(microseconds=1)
    assert not _forms(client, MATE) and not _forms(client, LIBRARY)
    Clock.at = due
    (daily,) = _forms(client, MATE)
    (library,) = _forms(client, LIBRARY)
    assert daily["item_id"] == str(receipt["item_id"])
    assert daily["key"] == library["key"] == "1"
    assert before == _state(db)
    url = post(client, START, daily)
    assert post(client, START, library) == url
    answer(db, client, url)
    assert count(db, "training_items") == 1 and count(db, "training_attempts") == 2


def _rehearse(db, key):
    # The copy can still be played without a grade or an enrollment.
    _launch(db, "copy", key=str(key), training=False)
    submit(db, "copy", SUBJECT, event_id="answer", move="b5c7")
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    assert [len(rows) for rows in _state(db)] == [1, 2, 2, 2, 4, 3, 3]
