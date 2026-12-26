"""Exercise admission on two connections and recovery from pre-existing duplicates."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from threading import Barrier

import pytest

from chess_coach import unified_fork_history
from chess_coach.db import Database
from chess_coach.objective_worker import process
from chess_coach.unified_fork_schedule import ForkUnavailable
from chess_coach.unified_session_events import submit
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import Clock, browser, count, get
from tests.fork_execution_support import LIBRARY, T, _forms, _integrity, _launch, _state
from tests.fork_import_games import SUBJECT, Game, add


def overlap(tmp_path, patch, local):
    with closing(Database(tmp_path / "seed-pair.sqlite")) as pair:
        local.connection.backup(pair.connection)
        assert add(pair, patch, Game(1, sync=True)) == 2
        for case in (_race, _settled, _queued):
            Clock.at = T
            with closing(Database(tmp_path / f"imports-{case.__name__}.sqlite")) as db:
                pair.connection.backup(db.connection)
                case(db, patch)
                _integrity(db)


def _race(db, patch):
    ready = Barrier(2)

    def compete(key):
        with closing(Database(db.path)) as other:
            ready.wait(timeout=10)
            try:
                return _launch(other, key, key=key)["attempt_id"]
            except ForkUnavailable:
                return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        winners = list(filter(None, pool.map(compete, ("1", "2"))))
    (winner,) = winners
    assert count(db, "unified_sessions") == count(db, "training_items") == 1
    assert count(db, "unified_training_enrollments") == 1
    assert _launch(db, "resume", key=winner)["attempt_id"] == winner


def _legacy(db, patch, *, queued):
    # Recreate two actual pre-guard schedules. Only the cross-import
    # check is disabled. Every proof and receipt still has to validate.
    with patch.context() as old:
        old.setattr(unified_fork_history, "check_imports", lambda *args, **kwargs: None)
        for key in ("1", "2"):
            _launch(db, key, key=key)
            Clock.at += timedelta(seconds=1)
            submit(db, key, SUBJECT, event_id="move", move="b5c7")
            if key == "1" or not queued:
                assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    return complete(db, "1", SUBJECT)


def _settled(db, patch):
    first = _legacy(db, patch, queued=False)
    second = complete(db, "2", SUBJECT)
    assert first["item_id"] != second["item_id"]
    Clock.at += timedelta(days=1)
    before = _state(db)
    client = browser(db, SUBJECT)
    assert "reconciliation" in get(client, LIBRARY) and not _forms(client, LIBRARY)
    for key in ("1", "2"):
        with pytest.raises(ForkUnavailable, match="reconciliation"):
            _launch(db, "review", key=key)
    assert complete(db, "1", SUBJECT) == first and complete(db, "2", SUBJECT) == second
    assert _state(db) == before


def _queued(db, patch):
    first = _legacy(db, patch, queued=True)
    # Even if the second result publishes, neither the worker nor manual
    # recovery may grade it on top of an already settled equivalent card.
    before = _state(db)
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    with pytest.raises(ForkUnavailable, match="reconciliation"):
        complete(db, "2", SUBJECT)
    assert _state(db)[:-1] == before[:-1]
    assert count(db, "objective_results") == 2
    assert complete(db, "1", SUBJECT) == first
