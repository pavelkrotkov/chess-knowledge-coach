"""Check grading, event timing and read-only sample comparisons."""

from chess_coach import related_fork_cache
from chess_coach.fork_progress_report import report
from chess_coach.objective_worker import process
from tests.objective_fork_support import SUBJECT


def samples(db, monkeypatch):
    pending = report(db, SUBJECT, "progress")
    assert pending["group_size"] == 20 and pending["direction"] is None
    assert pending["recent"]["counts"]["pending"] == 1
    process(db, SUBJECT)
    original_source = related_fork_cache.source_for_evidence
    checks = []

    def checked_source(*args, **kwargs):
        checks.append(1)
        return original_source(*args, **kwargs)

    version = db.connection.execute("PRAGMA data_version").fetchone()[0]
    changes = db.connection.total_changes
    with monkeypatch.context() as patch:
        patch.setattr(related_fork_cache, "source_for_evidence", checked_source)
        result = report(db, SUBJECT, "progress")
    assert len(checks) == 1
    _counts(result)
    _timing(db, result)
    _bounds(result)
    assert db.connection.total_changes == changes
    assert db.connection.execute("PRAGMA data_version").fetchone()[0] == version


def _counts(result):
    assert result["direction"] == "higher" and result["group_size"] == 20
    assert result["window_limited"]
    assert result["earlier"]["end"] < result["recent"]["start"]
    assert result["earlier"]["assisted"] == 1
    assert result["earlier"]["counts"]["unresolved"] == 1
    assert result["recent"]["counts"]["unresolved"] == 1


def _timing(db, result):
    assert result["rating_start"] == 1200 and result["deviation_start"] == 0
    # Timing comes from the same immutable event bound to the verified result.
    first_entry = result["earlier"]["items"][0]
    bound = db.connection.execute(
        "SELECT e.created_at FROM objective_requests q JOIN unified_session_events e "
        "ON e.attempt_id=q.attempt_id AND e.event_id=q.event_id WHERE q.attempt_id=?",
        (first_entry["attempt_id"],),
    ).fetchone()
    assert first_entry["answered_at"] == bound["created_at"]
    assert not result.get("answer_end")  # Assisted and unresolved checks stay descriptive.


def _bounds(result):
    from chess_coach.fork_progress_bounds import direction
    from chess_coach.fork_progress_samples import sample

    unknown = sample(
        [
            {**entry, "status": "unresolved"} if not entry.get("hints") else entry
            for entry in result["earlier"]["items"]
        ]
    )
    assert direction(unknown, result["recent"]) is None
    too_few = sample(
        [
            {**entry, "hints": 1} if index < 6 else entry
            for index, entry in enumerate(result["recent"]["items"])
        ]
    )
    assert direction(result["earlier"], too_few) is None
