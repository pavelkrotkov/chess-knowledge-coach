"""Bound database work on real scheduled histories with unrelated distractors."""

from datetime import timedelta

from chess_coach.scheduled_review_history import ATTEMPTS, SESSIONS
from chess_coach.training import create_training_item
from chess_coach.training_review import review_item_in_transaction
from chess_coach.unified_sessions import start
from tests.scheduled_review_cases import SOURCE, START, answer
from tests.scheduled_review_exclusions import pair, result


def _distractors(db, count):
    item = create_training_item(
        db, source_type="fixture", source_ref="unrelated", skill="fixture", operation="execute"
    )
    db.connection.execute("BEGIN")
    for index in range(count):
        review_item_in_transaction(db, item, "again", reviewed_at=START + timedelta(seconds=index))
    db.connection.commit()


def cutoff(db, patch):
    pair(db, patch)
    _distractors(db, 99)
    page = result(db)
    assert page["cutoff"] and not page["limited"]
    assert not page["pairs"] and page["first"] == 0 and page["unknown"] == 2


def _plan(connection, sql, params):
    return " ".join(row[3] for row in connection.execute("EXPLAIN QUERY PLAN " + sql, params))


def _work(connection, sql, params):
    # Count actual instructions separately, never replacing a browser guard.
    steps = 0

    def count():
        nonlocal steps
        steps += 1
        return 0

    connection.set_progress_handler(count, 1)
    try:
        assert len(connection.execute(sql, params).fetchall()) == 101
    finally:
        connection.set_progress_handler(None, 0)
    return steps


def _plans(connection):
    owner = (SOURCE["subject"], 101)
    sessions = _plan(connection, SESSIONS, owner)
    attempts = _plan(connection, ATTEMPTS, (101,))
    assert "idx_unified_sessions_subject" in sessions and sessions.count("SEARCH") == 3
    assert "TEMP B-TREE" not in sessions + attempts
    assert "SCAN training_attempts" in attempts
    # EXPLAIN QUERY PLAN calls both directions a scan. Verify a reverse
    # primary-key walk with a real stop, then measure both executed queries.
    instructions = {row[1] for row in connection.execute("EXPLAIN " + ATTEMPTS, (101,))}
    assert {"Last", "Prev", "DecrJumpZero"} <= instructions
    assert _work(connection, SESSIONS, owner) < 12000
    assert _work(connection, ATTEMPTS, (101,)) < 1500


def bounded(db, patch):
    # Populate both tails and a different owner with normal producers.
    # Repeated same-item reviews exhaust the shared event/evidence budget.
    _distractors(db, 450)
    for index in range(250):
        start(
            db,
            attempt_id=f"other-{index}",
            **(SOURCE | {"subject": "other-fixture", "training": False}),
        )
    for index in range(105):
        answer(db, patch, f"scheduled-{index}", START + timedelta(minutes=index))
    _plans(db.connection)
    commands = []
    from chess_coach import web_capture_plan

    reader = web_capture_plan._reader

    def traced(database):
        private = reader(database)
        private.connection.set_trace_callback(commands.append)
        return private

    patch.setattr(web_capture_plan, "_reader", traced)
    page = result(db)
    assert page["limited"] and page["cutoff"] and page["lookups"]
    assert page["inspected"] == 100 and page["unknown"] + len(page["pairs"]) == 100
    _queries(commands)


def _queries(commands):
    reads = [sql for sql in commands if sql.startswith("SELECT")]
    assert sum("FROM unified_sessions" in sql for sql in reads) == 1
    assert sum("FROM training_attempts" in sql for sql in reads) == 1
    # One publication check, two windows and at most 100 additional probes.
    assert len(reads) <= 103
    # The two ready-puzzle statements each perform two indexed lookups.
    assert len(reads) - 3 + sum("FROM puzzles " in sql for sql in reads) <= 100
