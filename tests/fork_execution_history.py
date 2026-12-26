"""Exercise historical overlaps, tied settlements and revoked pending work."""

from datetime import timedelta

import pytest

from chess_coach import (
    unified_capture_completion,
    unified_fork_schedule,
)
from chess_coach.evidence_review import review_evidence
from chess_coach.objective_worker import process
from chess_coach.unified_session_events import submit
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import Clock
from tests.fork_execution_support import _counts, _launch, _schedule
from tests.objective_fork_support import SUBJECT


def _legacy(db, patch, mode):
    # Reproduce pre-guard starts and publication using real events and grades.
    with patch.context() as old:
        old.setattr(unified_fork_schedule, "admit", lambda *a, **kw: None)
        old.setattr(unified_fork_schedule, "authorize", lambda *a: None)
        _launch(db, "z")
        _launch(db, "a")
        if mode == "tied":
            submit(db, "z", SUBJECT, event_id="move", move="e7d6")
            with old.context() as interrupted:
                interrupted.setattr(
                    unified_capture_completion,
                    "review_item_in_transaction",
                    lambda *a, **kw: (_ for _ in ()).throw(RuntimeError()),
                )
                assert process(db, SUBJECT)["outcomes"] == {"incorrect": 1}
        if mode != "both":
            submit(db, "a", SUBJECT, event_id="move", move="b5d6")
            assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
        if mode == "delayed":
            submit(db, "z", SUBJECT, event_id="move", move="e7d6")
    _blocked_history(db, mode)


def _blocked_history(db, mode):
    # All guards are live again, including for a delayed worker publication.
    before = _schedule(db)
    Clock.at += timedelta(days=3)
    if mode == "delayed":
        assert process(db, SUBJECT)["outcomes"] == {"incorrect": 1}
    with pytest.raises(ValueError, match="reconciliation"):
        _launch(db, "blocked")
    if mode in ("tied", "delayed"):
        with pytest.raises(ValueError, match="reconciliation"):
            complete(db, "z", SUBJECT)
    else:
        with pytest.raises(ValueError, match="reconciliation"):
            submit(db, "z", SUBJECT, event_id="late", move="e7d6")
    _prior_grade(db, mode, before)


def _prior_grade(db, mode, before):
    # An overlap freezes the schedule but leaves the saved grade readable.
    if mode != "both":
        assert complete(db, "a", SUBJECT)["rating"] == "good"
    _counts(db, 2, int(mode != "both"))
    assert _schedule(db) == before


def _stale(db, patch, case):
    _launch(db, "stale")
    submit(db, "stale", SUBJECT, event_id="move", move="b5d6")
    # Revoke before publication or between publication and receipt creation.
    if case == "verified":
        with patch.context() as interrupted:
            interrupted.setattr(
                unified_capture_completion,
                "review_item_in_transaction",
                lambda *a, **kw: (_ for _ in ()).throw(RuntimeError()),
            )
            assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    review_evidence(db, 1, decision="reject", actor="fixture")
    if case == "queued":
        assert process(db, SUBJECT)["outcomes"] == {"unresolved": 1}
    with pytest.raises(ValueError):
        complete(db, "stale", SUBJECT)
    _counts(db, 1, 0)
