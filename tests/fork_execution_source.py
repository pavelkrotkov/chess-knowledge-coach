"""Check bounded history scans and source replacement across the web and CLI."""

import pytest

from chess_coach import (
    training,
    unified_fork_history,
)
from chess_coach.evidence_review import review_evidence
from chess_coach.mapping_invalidation import supersede_mapping
from chess_coach.unified_session_events import submit
from tests.fork_defense_schedule import START, Clock, browser, count, get, post
from tests.fork_execution_support import LIBRARY, PLAN, _launch, _scheduled
from tests.objective_fork_support import SUBJECT


def _history(db, patch):
    _launch(db, "original")
    assert _launch(db, "original")["scheduled_action"] == "resume"
    original_hash = db.connection.execute("SELECT snapshot_hash FROM unified_sessions").fetchone()[
        0
    ]
    other = training.create_training_item(
        db, source_type="other", source_ref="fixture", skill="other", operation="execute"
    )
    original = dict(db.connection.execute("SELECT * FROM unified_sessions").fetchone())
    # Foreign enrollments must consume the global scan budget without
    # competing for the original card's per-item attempt limit.
    for n in range(260):
        row = original | {"attempt_id": str(n), "subject": "other"}
        db.connection.execute(
            "INSERT INTO unified_sessions VALUES(" + ",".join("?" for _ in row) + ")",
            tuple(row.values()),
        )
        db.connection.execute(
            "INSERT INTO unified_training_enrollments VALUES(?,?,?,?)",
            (str(n), other, "other", Clock.at.isoformat()),
        )
    db.connection.commit()
    assert _launch(db, "again")["attempt_id"] == "original"
    with patch.context() as full:
        full.setattr(unified_fork_history, "MAX_ROWS", 260)
        with pytest.raises(ValueError, match="reconciliation"):
            _launch(db, "truncated")
    with patch.context() as expired:
        expired.setattr(unified_fork_history, "monotonic", iter([0, 99]).__next__)
        with pytest.raises(ValueError, match="timed out"):
            submit(db, "original", SUBJECT, event_id="move", move="b5d6")
    assert count(db, "objective_requests") == 0
    _replace_source(db, original_hash)


def _replace_source(db, original_hash):
    review_evidence(db, 1, decision="reject", actor="fixture")
    with pytest.raises(ValueError):
        submit(db, "original", SUBJECT, event_id="move", move="b5d6")
    review_evidence(db, 1, decision="accept", actor="fixture")
    with pytest.raises(ValueError):
        _launch(db, "stale", expected_snapshot=original_hash)
    assert _launch(db, "replacement")["attempt_id"] == "replacement"
    assert count(db, "training_items") == 3


def replaced(db):
    client = browser(db, SUBJECT)
    (form,) = _scheduled(get(client, LIBRARY))
    url = post(client, START, form)
    assert url in get(client, PLAN)
    for decision in ("reject", "accept"):
        review_evidence(db, 1, decision=decision, actor="fixture")
        assert url not in get(client, PLAN)
        get(client, url, 404)
        post(client, START, form, 400)
        post(client, START, {k: v for k, v in form.items() if k != "snapshot"}, 400)
    assert count(db, "training_items") == count(db, "unified_sessions") == 1
    _supersede(db, client, form, url)


def _supersede(db, client, form, url):
    # Reacceptance produces a different source. Supersession invalidates even
    # that fresh offer and cannot grade the previous attempt.
    (fresh,) = _scheduled(get(client, LIBRARY))
    assert fresh["snapshot"] != form["snapshot"]
    current = post(client, START, fresh)
    assert current != url and current in get(client, PLAN)
    run_id = db.connection.execute(
        "SELECT mapping_run_id FROM evidence_mappings WHERE id=1"
    ).fetchone()[0]
    with db.connection:
        supersede_mapping(db, run_id)
    assert current not in get(client, PLAN)
    get(client, current, 404)
    post(client, START, fresh, 400)
    assert count(db, "training_attempts") == 0
