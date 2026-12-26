"""Check current admission independently of the historical report fixtures."""

from contextlib import closing
from datetime import datetime, timedelta

import pytest

from chess_coach.objective_worker import process
from chess_coach.training import review_item
from chess_coach.unified_fork_schedule import ForkUnavailable
from chess_coach.unified_sessions import start
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import Clock, count
from tests.fork_execution_support import _interrupt, _state
from tests.fork_repeat_practice import first_answer
from tests.fork_repeat_workflow import START, case_patch
from tests.objective_fork_support import SUBJECT, owned_fork


def controls(root, monkeypatch):
    # Start each control from a newly analyzed miss. No case inherits a
    # clock, interrupted worker, transaction or saved grade from another.
    for case in (_pending, _early, _intervening):
        path = root / case.__name__ / "practice.sqlite"
        path.parent.mkdir(parents=True)
        with case_patch(monkeypatch, case.__name__) as patch:
            db, evidence = owned_fork(path, patch, "f6g5")
            with closing(db):
                source = first_answer(db, evidence, patch, START)
                Clock.at += timedelta(seconds=1)
                case(db, source, patch)


def _pending(db, source, patch):
    # A queued answer still owns its card after verification if saving the
    # grade failed. Both launches must return the first attempt.
    for action in ("wait", "recover"):
        resumed = start(db, attempt_id="duplicate", **source)
        assert (resumed["attempt_id"], resumed["scheduled_action"]) == ("owned-first", action)
        assert count(db, "unified_sessions") == count(db, "unified_training_enrollments") == 1
        if action == "wait":
            _interrupt(db, patch, "incorrect")
    receipt = complete(db, "owned-first", SUBJECT)
    assert receipt["rating"] == "again"
    assert complete(db, "owned-first", SUBJECT) == receipt
    assert count(db, "training_attempts") == count(db, "unified_training_completions") == 1


def _early(db, source, patch):
    assert process(db, SUBJECT)["outcomes"] == {"incorrect": 1}
    due = datetime.fromisoformat(complete(db, "owned-first", SUBJECT)["due"])
    Clock.at = due - timedelta(microseconds=1)
    # The denied start must roll back the provisional identifier so the
    # same request can succeed at the exact due instant.
    before = _state(db)
    with pytest.raises(ForkUnavailable, match="not due"):
        start(db, attempt_id="repeat", **source)
    assert _state(db) == before
    Clock.at = due
    assert start(db, attempt_id="repeat", **source)["attempt_id"] == "repeat"
    assert count(db, "training_items") == 1 and count(db, "unified_training_enrollments") == 2


def _intervening(db, source, patch):
    assert process(db, SUBJECT)["outcomes"] == {"incorrect": 1}
    # The old unlinked rating used by the report must be impossible through
    # the current public scheduler, even with a valid item and timestamp.
    card = complete(db, "owned-first", SUBJECT)["item_id"]
    Clock.at = START + timedelta(seconds=10)
    before = _state(db)
    with pytest.raises(ValueError, match="verified practice attempt"):
        review_item(db, card, "again", reviewed_at=Clock.at)
    assert _state(db) == before
