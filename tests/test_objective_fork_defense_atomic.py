"""Atomic revalidation and immutable event controls for owned fork defense."""

import sqlite3
from io import StringIO

import pytest

from chess_coach.objective_verify import compute
from chess_coach.objective_worker import process
from chess_coach.unified_session_events import submit
from tests.test_fork_defense_pipeline import LEARNER
from tests.test_objective_fork_defense import begin, fixture


def _duplicate_worker_call(monkeypatch):
    from chess_coach.unified_sessions import start
    from chess_coach.unified_training_complete import complete
    from tests.fork_defense_schedule import count
    from tests.test_objective_fork_defense import VERSION

    monkeypatch.setattr("chess_coach.analysis_transaction.TemporaryFile", lambda **kw: StringIO())
    db, evidence = fixture(":memory:", monkeypatch)
    start(
        db,
        attempt_id="fork-defense",
        subject=LEARNER,
        source_type="own-game",
        version=VERSION,
        key=str(evidence),
        training=True,
    )
    original = submit(db, "fork-defense", LEARNER, event_id="answer", move="a1b1")
    assert process(db, LEARNER)["outcomes"] == {"correct": 1}
    assert process(db, LEARNER)["processed"] == 0
    assert db.connection.execute("SELECT COUNT(*) FROM objective_results").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        db.connection.execute("UPDATE objective_results SET result_json='{}'")
    db.connection.rollback()
    assert submit(db, "fork-defense", LEARNER, event_id="answer", move="a1b1") == original
    assert complete(db, "fork-defense", LEARNER)["rating"] == "good"
    assert count(db, "unified_training_completions") == count(db, "training_attempts") == 1
    assert count(db, "evidence_mappings") == 2
    db.close()


def test_duplicate_worker_call_keeps_one_immutable_result(monkeypatch, tmp_path):
    from tests.fork_defense_daily import (
        daily_default,
        daily_rejected,
        daily_superseded,
        daily_timed,
    )
    from tests.fork_defense_history import displaced, long_history, paged, reviewed_links, shared
    from tests.fork_defense_listing import history_work, mixed_page, rehearsal_links
    from tests.fork_defense_mastery import direct_replacement, source_replacement, source_review
    from tests.fork_defense_schedule import controls, round_trip, setup, stale
    from tests.fork_execution_schedule import journeys
    from tests.scheduled_review_defense import verify

    # Close execution databases and restore the clock before defense setup.
    with monkeypatch.context() as patch:
        journeys(tmp_path, patch)

    verify(tmp_path, monkeypatch)

    # Restore the worker's fake engine before creating any browser fixtures.
    with monkeypatch.context() as patch:
        _duplicate_worker_call(patch)

    # Each workflow opens the same named in-memory database. Close its last
    # connection and restore the clock before the next workflow uses that name.
    for workflow in (
        round_trip,
        controls,
        stale,
        reviewed_links,
        rehearsal_links,
        mixed_page,
        history_work,
        long_history,
        displaced,
        paged,
        shared,
        source_review,
        source_replacement,
        direct_replacement,
        daily_default,
        daily_timed,
        daily_superseded,
        daily_rejected,
    ):
        with monkeypatch.context() as patch:
            try:
                db, evidence = setup(patch)
                try:
                    workflow(db, evidence, patch)
                finally:
                    db.close()
            except Exception as error:
                error.add_note(f"Fork defense workflow {workflow.__name__}")
                raise


def test_concurrent_workers_publish_one_immutable_result(tmp_path, monkeypatch, capsys):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from chess_coach.db import Database
    from tests.fork_execution_schedule import overlap

    # The racing starts use their own connections and a separate source.
    with monkeypatch.context() as patch:
        overlap(tmp_path, patch, capsys)

    path = tmp_path / "concurrent.sqlite"
    db, evidence = fixture(path, monkeypatch)
    begin(db, evidence)
    submit(db, "fork-defense", LEARNER, event_id="answer", move="a1b1")
    db.close()
    barrier = Barrier(2)

    def verify_after_barrier(db, request, clock, *, seconds):
        barrier.wait(timeout=5)
        return compute(db, request, clock, seconds=seconds)

    def work(_):
        connection = Database(path)
        try:
            return process(connection, LEARNER, verifier=verify_after_barrier)
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(work, range(2)))
    assert all(result["outcomes"] == {"correct": 1} for result in results)
    db = Database(path)
    assert db.connection.execute("SELECT COUNT(*) FROM objective_results").fetchone()[0] == 1
    db.close()
