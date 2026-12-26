"""Distinguish verified game identity from board similarity and disputed claims."""

from contextlib import closing
from datetime import timedelta

import pytest

from chess_coach import unified_fork_history
from chess_coach.db import Database
from chess_coach.evidence_review import review_evidence
from chess_coach.objective_worker import process
from chess_coach.unified_fork_schedule import ForkUnavailable
from chess_coach.unified_session_events import submit
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import Clock, browser, count
from tests.fork_execution_support import LIBRARY, T, _forms, _integrity, _launch, _state
from tests.fork_import_games import OTHER, SITE, SUBJECT, Game, add


def controls(tmp_path, patch, local):
    for name, first, second, case in (
        ("distinct", Game(1), Game(1, OTHER, sync=True), _distinct),
        ("conflict", Game(1), Game(2, OTHER, game_id="AbCd1234"), _disputed),
        ("local-only", Game(1, "?"), Game(2, "?"), _repeat),
        ("reply", Game(1), Game(2, SITE + "xyZ9/black", moves="f6g5 e8f7"), _repeat),
        ("rejected", Game(1), Game(2, sync=True), _reject),
    ):
        Clock.at = T
        with closing(Database(tmp_path / f"imports-{name}.sqlite")) as db:
            if first == Game(1):
                local.connection.backup(db.connection)
            else:
                db.initialize()
                assert add(db, patch, first) == 1
            assert add(db, patch, second) == 2
            _launch(db, "first")
            case(db, patch)
            _integrity(db)


def _distinct(db, patch):
    # Same players, time, moves and starting board, two independent IDs.
    _launch(db, "second", key="2")
    before = _state(db)
    with patch.context() as expired:
        expired.setattr(unified_fork_history, "monotonic", iter([0, 0, 99]).__next__)
        with pytest.raises(ForkUnavailable, match="timed out"):
            _launch(db, "late")
    assert _state(db) == before
    for attempt in ("first", "second"):
        Clock.at += timedelta(seconds=1)
        submit(db, attempt, SUBJECT, event_id="move", move="b5c7")
    assert process(db, SUBJECT)["outcomes"] == {"correct": 2}
    assert complete(db, "first", SUBJECT)["item_id"] != complete(db, "second", SUBJECT)["item_id"]
    assert count(db, "training_attempts") == 2


def _disputed(db, patch):
    # A conflicting GameId cannot claim or redirect the first schedule.
    (offer,) = _forms(browser(db, SUBJECT), LIBRARY)
    assert offer["key"] == "2"
    assert _launch(db, "original")["attempt_id"] == "first"


def _repeat(db, patch):
    before = _state(db)
    with pytest.raises(ForkUnavailable):
        _launch(db, "repeat", key="2", subject=SUBJECT.upper())
    with pytest.raises(ValueError):
        _launch(db, "foreign", key="2", subject="other")
    assert before == _state(db)
    assert count(db, "unified_sessions") == 1


def _reject(db, patch):
    _repeat(db, patch)
    review_evidence(db, 1, decision="reject", actor="fixture")
    with pytest.raises(ValueError):
        submit(db, "first", SUBJECT, event_id="move", move="b5c7")
    # The stale source may neither redirect the current offer nor grade it.
    assert _launch(db, "second", key="2")["attempt_id"] == "second"
    assert count(db, "training_attempts") == 0
