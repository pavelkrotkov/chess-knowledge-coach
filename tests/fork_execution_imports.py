"""Keep the first scheduled decision through a second, independent import route."""

from contextlib import closing, contextmanager
from datetime import timedelta

import pytest

from chess_coach.db import Database
from tests.fork_defense_schedule import START, Clock, browser, count, get, play, post
from tests.fork_execution_support import (
    LIBRARY,
    T,
    _forms,
    _integrity,
    _interrupt,
    _launch,
    _scheduled,
    _state,
)
from tests.fork_import_due import answer, choice, review
from tests.fork_import_games import SITE, SUBJECT, Game, add

LOCAL = Game(1)
SYNC = Game(1, sync=True)
PLAYER = Game(1, SITE + "abcd/white", override=True)


@contextmanager
def first_import(path, patch, game):
    with closing(Database(path)) as seed:
        seed.initialize()
        assert add(seed, patch, game) == 1
        yield seed


def journeys(tmp_path, patch):
    Clock.at = T.replace(microsecond=0)
    # Only the first import is common. The next evidence key depends on
    # whether the player has already earned a grade in this database.
    with (
        first_import(tmp_path / "seed-local.sqlite", patch, LOCAL) as local,
        first_import(tmp_path / "seed-sync.sqlite", patch, SYNC) as sync,
        first_import(tmp_path / "seed-player.sqlite", patch, PLAYER) as player,
    ):
        _journeys(tmp_path, patch, {LOCAL: local, SYNC: sync, PLAYER: player})


def _journeys(tmp_path, patch, seeds):
    # Replay three points in time in each order. An ordinary reimport
    # can arrive after grading, before both offers, or while the worker
    # still owns a queued answer from the player-specific link.
    for name, first, second, case in (
        ("local", LOCAL, SYNC, _after),
        ("sync", SYNC, LOCAL, _after),
        ("offers", LOCAL, SYNC, _offers),
        ("stale", SYNC, LOCAL, _offers),
        ("pending", PLAYER, SYNC, _pending),
        ("reverse-link", SYNC, PLAYER, _pending),
    ):
        Clock.at = T.replace(microsecond=0)
        with closing(Database(tmp_path / f"imports-{name}.sqlite")) as db:
            seeds[first].connection.backup(db.connection)
            client = browser(db, SUBJECT)
            case(db, client, patch, second)
            # Identical text still has two source records. The player
            # links deliberately differ from the base URL stored by sync.
            records = db.connection.execute("SELECT count(*),count(DISTINCT pgn) FROM games")
            assert tuple(records.fetchone()) == (2, 2 if PLAYER in (first, second) else 1)
            _integrity(db)


def _after(db, client, patch, second):
    page = get(client, LIBRARY)
    offer = choice(page, "Practice and schedule this fork")
    assert _scheduled(page) == [offer] and offer["training"] == "1"
    attempt = answer(db, client, post(client, START, offer))
    key = add(db, patch, second)
    assert key == 3
    review(db, client, attempt, key)


def _offers(db, client, patch, second):
    assert add(db, patch, second) == 2
    # Both clients hold genuine signed offers issued before enrollment.
    # The second client can still resume the original key.
    other = browser(db, SUBJECT)
    offers = {form["key"]: form for form in _forms(other, LIBRARY)}
    assert offers.keys() == {"1", "2"}
    first = {f["key"]: f for f in _forms(client, LIBRARY)}["1"]
    url = post(client, START, first)
    assert post(other, START, offers["1"]) == url
    _compete(db, other, offers, second)
    attempt = answer(db, client, url)
    before = _state(db)
    for form in offers.values():
        post(other, START, form, 400)
    assert before == _state(db)
    review(db, other, attempt, 2)


def _compete(db, other, offers, second):
    # In the reverse order key 2 is first submitted only after grading.
    if second.sync:
        post(other, START, offers["2"], 400)
        assert count(db, "training_items") == count(db, "unified_sessions") == 1
        assert count(db, "unified_training_enrollments") == 1


def _pending(db, client, patch, second):
    (offer,) = _forms(client, LIBRARY)
    url = post(client, START, offer)
    Clock.at += timedelta(seconds=1)
    attempt = play(client, url, "b5c7")["attempt"]
    assert add(db, patch, second) == 2
    Clock.at += timedelta(seconds=1)
    # Interrupt the grade after the real scheduler write. The original
    # attempt must remain recoverable through the same link after rollback.
    for action in ("wait", "recover"):
        assert not _forms(client, LIBRARY) and url in get(client, LIBRARY)
        assert _launch(db, "again")["scheduled_action"] == action
        with pytest.raises(ValueError, match="another import"):
            _launch(db, "copy", key="2")
        assert count(db, "unified_sessions") == count(db, "training_items") == 1
        if action == "wait":
            _interrupt(db, patch, "correct")
    review(db, client, attempt, 2)
