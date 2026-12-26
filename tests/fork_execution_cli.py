"""Recover a CLI enrollment through rendered links before and after displacement."""

from datetime import datetime, timedelta

from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import MOVE, START, Clock, browser, count, forms, get, post
from tests.fork_execution_games import _displace
from tests.fork_execution_offers import ATTEMPT, _begin
from tests.fork_execution_return import _follow
from tests.fork_execution_support import (
    FINISH,
    LIBRARY,
    PLAN,
    _interrupt,
    _launch,
    _link,
    _scheduled,
)
from tests.objective_fork_support import SUBJECT


def journey(db, patch, *, older):
    client = browser(db, SUBJECT)
    url, offer = _begin(db, client)
    if older:
        _displace(db, ATTEMPT, key=1)
    # A case variant can rehearse but cannot own the enrolled session.
    _launch(db, "foreign", subject=SUBJECT.upper(), training=False)
    before = _foreign(db)
    assert post(client, START, offer) == url
    _move(db, client, url, older)
    _interrupt(db, patch, "correct")
    _finish(db, client, url, older)
    assert _foreign(db) == before


def _foreign(db):
    return [
        tuple(row)
        for row in db.connection.execute(
            """SELECT * FROM unified_sessions s LEFT JOIN unified_session_events e USING(attempt_id)
           WHERE s.subject=?""",
            (SUBJECT.upper(),),
        )
    ]


def _open(db, client, url, label, older):
    version = db.connection.execute("PRAGMA data_version").fetchone()[0]
    page = get(client, LIBRARY)
    if older:
        # Older games leave both previews. Follow the Library's explicit
        # link into the bounded Daily scan instead of synthesizing an ID.
        assert url not in page and url not in get(client, "/library")
        page = get(client, _link(page, "Find unfinished scheduled forks"))
    assert _link(page, label) == url
    result = _follow(db, client, url, label)
    assert db.connection.execute("PRAGMA data_version").fetchone()[0] == version
    return result


def _move(db, client, url, older):
    (answer,) = forms(_open(db, client, url, "Resume scheduled fork", older), MOVE)
    assert answer["attempt"] == ATTEMPT
    post(client, MOVE, answer | {"csrf": "bad", "move": "b5c7"}, 403)
    post(client, MOVE, answer | {"attempt": "round%2F1", "move": "b5c7"}, 409)
    assert count(db, "objective_requests") == 0
    assert post(client, MOVE, answer | {"move": "b5c7"}) == url
    pending = _open(db, client, url, "Check queued verification", older)
    assert "Verification is queued" in pending and not forms(pending, FINISH)


def _finish(db, client, url, older):
    (finish,) = forms(_open(db, client, url, "Finish learning", older), FINISH)
    assert finish["attempt"] == ATTEMPT
    post(client, FINISH, finish | {"csrf": "bad"}, 403)
    assert post(client, FINISH, finish) == post(client, FINISH, finish) == url
    assert "Learning result: success" in get(client, url)
    receipt = complete(db, ATTEMPT, SUBJECT)
    assert receipt["rating"] == "good"
    _due(db, client, url, receipt)


def _due(db, client, url, receipt):
    # Opening the due review must not repeat the original grade or create
    # another schedule, even if the old completion is delivered again.
    Clock.at = datetime.fromisoformat(receipt["due"]) - timedelta(microseconds=1)
    assert not [f for f in _scheduled(get(client, PLAN)) if f.get("item_id")]
    Clock.at += timedelta(microseconds=1)
    (due,) = [
        f for f in _scheduled(get(client, PLAN)) if f.get("item_id") == str(receipt["item_id"])
    ]
    next_url = post(client, START, due)
    assert next_url != url and post(client, START, due) == next_url
    assert forms(get(client, next_url), MOVE)
    _unchanged(db, receipt)


def _unchanged(db, receipt):
    # Only the due launch added an enrollment. All learning writes still
    # belong to the first attempt and its single verified move.
    assert count(db, "unified_training_enrollments") == 2
    assert count(db, "objective_requests") == count(db, "objective_results") == 1
    assert complete(db, ATTEMPT, SUBJECT) == receipt
    assert count(db, "training_items") == count(db, "training_attempts") == 1
    assert count(db, "unified_training_completions") == 1
