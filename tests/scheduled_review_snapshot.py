"""The original recommendation owns its own budget, followed by one safe read."""

from types import SimpleNamespace

from chess_coach import capture_plan, web_capture_plan
from tests.scheduled_review_cases import client_for
from tests.scheduled_review_exclusions import pair, result


def deadline(db, patch):
    pair(db, patch)
    clock = SimpleNamespace(monotonic=lambda: 0.0)
    patch.setattr(web_capture_plan, "time", clock)
    # Use one monotonic clock across browser checks and the added computation.
    patch.setattr("chess_coach.opening_queue_budget.time", clock)
    patch.setattr("chess_coach.tactical_course_budget.time", clock)
    real = web_capture_plan.timing_report

    def expire(points, subject, requested):
        assert points.db.connection.in_transaction
        clock.monotonic = lambda: 1.5
        measured = real(points, subject, requested)
        clock.monotonic = lambda: 2.1
        return measured

    patch.setattr(web_capture_plan, "timing_report", expire)
    assert result(db) is None
    assert not db.connection.in_transaction
    assert db.connection.execute("SELECT count(*) FROM unified_sessions").fetchone()[0] == 2


def version_change(db, patch):
    pair(db, patch)
    read = client_for(db.path)
    original = capture_plan.report

    def changed(request_db, subject, corpus):
        assert not request_db.connection.in_transaction
        capture = original(request_db, subject, corpus)
        db.connection.execute("UPDATE training_items SET source_ref='changed'")
        db.connection.commit()
        return capture

    patch.setattr(capture_plan, "report", changed)
    page = read()
    assert "temporarily unavailable" in page and "/unified/" not in page


def unavailable(db, patch):
    pair(db, patch)

    def failed(*args):
        raise ValueError("no capture example")

    patch.setattr(capture_plan, "report", failed)
    page = client_for(db.path)()
    assert "temporarily unavailable" in page and "1 comparable completion" in page
