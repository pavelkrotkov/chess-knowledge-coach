"""Check stable read work and lineage for one fixed pair of owned attempts."""

from unittest.mock import patch

import pytest

from chess_coach import unified_fork_learning, unified_source_current
from chess_coach.fork_progress_repeat import example
from tests.fork_repeat_workflow import START
from tests.objective_fork_support import SUBJECT


def _measure(db):
    conn = db.connection
    statements = []
    steps = 0

    def tick():
        nonlocal steps
        steps += 1
        return 0

    changes = conn.total_changes
    conn.execute("PRAGMA query_only=ON")
    conn.set_progress_handler(tick, 1)
    conn.set_trace_callback(statements.append)
    try:
        with (
            patch.object(
                unified_source_current,
                "resolve_source",
                wraps=unified_source_current.resolve_source,
            ) as resolve,
            patch.object(
                unified_fork_learning, "proof", wraps=unified_fork_learning.proof
            ) as proof,
        ):
            pair = example(db, SUBJECT, START.replace(year=2026), lambda: None)
    finally:
        conn.set_progress_handler(None, 0)
        conn.set_trace_callback(None)
        conn.execute("PRAGMA query_only=OFF")
    assert not conn.in_transaction and changes == conn.total_changes
    assert pair and pair["due"] and resolve.call_count == 1
    assert [call.args[1]["attempt_id"] for call in proof.call_args_list] == [
        "owned-first",
        "owned-repeat",
    ]
    # The pipeline marker also reads the latest attempt by job via its index.
    # Only global exclusion reads depend on analysis_run_id in the WHERE clause.
    assert (
        sum("FROM deep_analysis_attempts WHERE analysis_run_id" in sql for sql in statements) == 1
    )
    assert sum("CROSS JOIN deep_analysis_current" in sql for sql in statements) == 2
    return steps, pair


def _jobs(conn, size):
    # Other owners, same game. No current selection for this learner.
    conn.executemany(
        """INSERT INTO deep_selection_runs(game_id,learner_key,cheap_run_id,selector_version,
        input_fingerprint,selection_fingerprint,config_json,coverage_json)
        VALUES(1,?,1,'fixture','input','selection','{}','{}')""",
        ((f"unrelated-{i}",) for i in range(size)),
    )
    conn.execute(
        "INSERT INTO deep_selection_current SELECT game_id,learner_key,id FROM deep_selection_runs"
    )
    conn.execute(
        "INSERT INTO deep_selection_items SELECT id,2,1,'control','[]' FROM deep_selection_runs"
    )
    conn.execute("""INSERT INTO deep_analysis_jobs(selection_id,position_id,config_fingerprint,config_json,status)
        SELECT selection_id,position_id,'fixture','{}','pending' FROM deep_selection_items""")
    conn.execute(
        "INSERT INTO deep_analysis_current SELECT selection_id,position_id,id FROM deep_analysis_jobs"
    )
    conn.commit()


def _history(conn, first, last):
    conn.executemany(
        """INSERT INTO deep_analysis_attempts(job_id,attempt_number,status,detail,comparison)
           VALUES(1,?,'interrupted','fixture','unknown')""",
        ((i,) for i in range(first, last + 1)),
    )
    conn.commit()


def fixed_pair(db):
    conn = db.connection
    base, expected = _measure(db)
    size = 1024
    _jobs(conn, size)
    jobs, same = _measure(db)
    _history(conn, 1, 4 * size)
    attempts, again = _measure(db)
    assert expected == same == again
    assert jobs - base < size
    # No reverse index. Allow one global exclusion scan, never one per check.
    assert attempts - jobs < 8 * 4 * size
    conn.execute("DELETE FROM deep_analysis_current WHERE job_id=1")
    conn.execute(
        """INSERT INTO deep_analysis_attempts(job_id,attempt_number,status,detail,comparison,analysis_run_id)
        VALUES(1,?,'interrupted','fixture','unknown',1)""",
        (4 * size + 1,),
    )
    conn.commit()
    assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    with pytest.raises(ValueError):
        example(db, SUBJECT, START.replace(year=2026), lambda: None)
