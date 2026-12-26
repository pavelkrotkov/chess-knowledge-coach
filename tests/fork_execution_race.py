"""Serialize competing SQLite starts, then resume an interrupted review."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from types import SimpleNamespace

import pytest

from chess_coach.cli_unified_training import handle_start
from chess_coach.db import Database
from chess_coach.objective_fork_contract import MISS_VERSION
from chess_coach.objective_worker import process
from chess_coach.unified_session_events import submit
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import START, Clock, browser, count, forms, get, post
from tests.fork_execution_support import LIBRARY, T, _counts, _forms, _interrupt, _launch, _schedule
from tests.objective_fork_support import SUBJECT


def _race(db):
    ready = Barrier(2)

    def compete(name):
        other = Database(db.path)
        try:
            ready.wait(timeout=10)
            return _launch(other, name)["attempt_id"]
        finally:
            other.close()

    # Each contender owns a separate connection to the same card.
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(compete, ["z-first", "a-second"])
    assert a == b
    assert count(db, "unified_sessions") == 1
    _counts(db, 1, 0)
    return a


def _recover(db, patch, client, url):
    # Verify that interrupted settlement can be retried from the browser
    # without a new CLI enrollment or a second verification request.
    _interrupt(db, patch, "incorrect")
    _counts(db, 1, 0)
    assert _launch(db, "recover")["scheduled_action"] == "recover"
    assert "Finish learning" in get(client, LIBRARY)
    (form,) = forms(get(client, url), "/unified/complete-learning")
    assert post(client, "/unified/complete-learning", form) == url
    assert post(client, "/unified/complete-learning", form) == url
    _counts(db, 1, 1)


def _workflow(db, patch, capsys):
    client = browser(db, SUBJECT)
    # The Library form predates both contenders. Opening it must resume
    # the winner, even after its move has entered the verification queue.
    (stale,) = _forms(client, LIBRARY)
    attempt = _race(db)
    url = "/unified/" + attempt
    assert post(client, START, stale) == url
    assert url in get(client, LIBRARY)
    assert not _forms(client, LIBRARY) and not _forms(client, "/plan")
    with pytest.raises(ValueError, match="spelling"):
        _launch(db, "case", subject=SUBJECT.upper())
    with pytest.raises(ValueError):
        _launch(db, "other", subject="other")
    with pytest.raises(ValueError):
        _launch(db, "wrong", item_id=999)
    _queued(db, client, attempt, stale, url, capsys)
    _recover(db, patch, client, url)
    _settled(db, client, attempt, stale, url)


def _queued(db, client, attempt, stale, url, capsys):
    # Delay publication until the next due instant. The pending move still
    # owns the card in both browsers and the CLI.
    Clock.at = T + timedelta(seconds=1)
    submit(db, attempt, SUBJECT, event_id="answer", move="e7d6")
    assert post(client, START, stale) == url
    assert "Retry learning update" not in get(client, url)
    assert not _forms(client, LIBRARY) and not _forms(client, "/plan")
    Clock.at = T + timedelta(seconds=61)
    args = SimpleNamespace(
        attempt="cli",
        subject=SUBJECT,
        source="own-game",
        version=MISS_VERSION,
        key="1",
        training=True,
        training_item_id=1,
    )
    capsys.readouterr()
    handle_start(db, args)
    result = json.loads(capsys.readouterr().out)
    assert (result["attempt_id"], result["scheduled_action"]) == (attempt, "wait")


def _settled(db, client, attempt, stale, url):
    with pytest.raises(ValueError):
        complete(db, attempt, SUBJECT, event_id="another")
    first = complete(db, attempt, SUBJECT)
    assert first["rating"] == "again" and first["due"] == Clock.at.isoformat()
    with pytest.raises(ValueError, match="just settled"):
        _launch(db, "tied")
    assert not _forms(client, "/plan") and not _forms(client, LIBRARY)
    # Settlement equality is ambiguous even when the card is already due.
    Clock.at += timedelta(microseconds=1)
    _second(db, client, attempt, stale, url, first)


def _second(db, client, attempt, stale, url, first):
    # Reposting this due form resumes the second session. The first
    # receipt remains immutable when replayed after that success.
    (due,) = _forms(client, "/plan")
    second = post(client, START, due)
    assert second != url and post(client, START, due) == second
    move = second.split("/")[-1]
    submit(db, move, SUBJECT, event_id="answer", move="b5d6")
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    assert complete(db, attempt, SUBJECT) == first
    _counts(db, 2, 2)
    _next_due(db, client, due, stale, second)


def _next_due(db, client, due, stale, second):
    # Recheck both original offers on either side of the new due boundary.
    next_due = Clock.at + timedelta(minutes=10)
    assert _schedule(db)[2:] == (next_due.isoformat(), Clock.at.isoformat())
    Clock.at = next_due - timedelta(microseconds=1)
    assert not _forms(client, "/plan")
    post(client, START, due, 400)
    post(client, START, stale, 400)
    Clock.at = next_due
    assert len(_forms(client, "/plan")) == 1
    assert post(client, START, due) != second
    _counts(db, 3, 2)
