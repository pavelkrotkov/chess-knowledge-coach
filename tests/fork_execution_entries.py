"""Start the same missed fork from two previously rendered, authenticated pages."""

from contextlib import closing
from datetime import timedelta

from chess_coach.db import Database
from chess_coach.objective_worker import process
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import BASE, MOVE, START, Clock, browser, count, forms, get, post
from tests.fork_execution_games import _games
from tests.fork_execution_support import LIBRARY, T, _forms, _schedule, _state
from tests.objective_fork_support import SUBJECT, owned_fork


def daily_library(path, patch):
    Clock.at = T.replace(microsecond=0)
    with closing(Database(path)) as db:
        db.initialize()
        # Daily needs two dated misses. Play Black in the second game.
        for index, mirrored in ((1, False), (2, True)):
            with patch.context() as engine:
                seed, _ = owned_fork(":memory:", engine, "f6g5", mirrored=mirrored)
                with closing(seed):
                    pgn = seed.connection.execute("SELECT pgn FROM games").fetchone()[0]
                    _games(db, [index], source=pgn)
        daily = browser(db, SUBJECT)
        _start(db, daily, daily.application.test_client())


def _handoff(db, form):
    # Reopen the same database in a fresh app. Only CSRF is session-specific.
    client = browser(db, SUBJECT)
    get(client, "/plan")
    with client.session_transaction(base_url=BASE) as session:
        return client, form | {"csrf": session["csrf"]}


def _start(db, daily, library):
    # Both offers must predate enrollment, and both move forms must predate grading.
    (plan,) = _forms(daily, "/plan?minutes=10&goal=fork")
    (offer,) = [f for f in _forms(library, LIBRARY) if f["key"] == "2"]
    assert plan["key"] == "2" and plan["window_offer"]
    daily, plan = _handoff(db, plan)
    library, offer = _handoff(db, offer)
    url = post(daily, START, plan)
    Clock.at += timedelta(seconds=1)
    assert post(library, START, offer) == url
    assert plan["snapshot"] == offer["snapshot"] and plan["snapshot"]
    assert count(db, "unified_sessions") == count(db, "unified_training_enrollments") == 1
    assert count(db, "training_attempts") == 0
    _answer(db, daily, library, url)


def _answer(db, daily, library, url):
    (first,) = forms(get(daily, url), MOVE)
    (stale,) = forms(get(library, url), MOVE)
    assert first["attempt"] == stale["attempt"]
    Clock.at += timedelta(seconds=1)
    assert post(daily, MOVE, first | {"move": "b4c2"}) == url
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    _stale(db, library, stale)


def _stale(db, client, stale):
    due = Clock.at + timedelta(minutes=10)
    receipt = complete(db, stale["attempt"], SUBJECT)
    assert receipt["rating"] == "good" and receipt["due"] == due.isoformat()
    assert _schedule(db)[2:] == (due.isoformat(), Clock.at.isoformat())
    before = _state(db)
    # One card, grade, enrollment and receipt. Two source observations plus
    # one review mapping, one verification request and one result.
    assert [len(rows) for rows in before] == [1, 1, 1, 1, 3, 1, 1]
    Clock.at += timedelta(seconds=2)
    post(client, MOVE, stale | {"move": "b4c2"}, 400)
    assert process(db, SUBJECT)["processed"] == 0
    assert complete(db, stale["attempt"], SUBJECT) == receipt
    assert _state(db) == before

    _due(client, due, receipt)


def _due(client, due, receipt):
    mate = "/plan?minutes=10&goal=mate"
    Clock.at = due - timedelta(microseconds=1)
    assert not _forms(client, mate)
    Clock.at = due
    (repeat,) = _forms(client, mate)
    assert repeat["key"] == "2" and repeat["item_id"] == str(receipt["item_id"])
