"""Use a frozen clock, one source and real schedule and evidence links."""

import re
from datetime import UTC, datetime
from html import unescape

from chess_coach import (
    unified_capture_completion,
)
from chess_coach.objective_fork_contract import MISS_VERSION
from chess_coach.objective_worker import process
from chess_coach.unified_sessions import start
from tests.fork_defense_schedule import START, count, forms, get
from tests.objective_fork_support import SUBJECT

LIBRARY = "/library?family=fork"
T = datetime(2026, 12, 12, 12, 0, 0, 123456, tzinfo=UTC)


PLAN = "/plan?goal=fork&minutes=1"
FINISH = "/unified/complete-learning"


def _launch(db, attempt, **kw):
    options = dict(
        subject=SUBJECT, source_type="own-game", version=MISS_VERSION, key="1", training=True
    )
    return start(db, attempt_id=attempt, **(options | kw))


def _counts(db, enrollments, grades, assisted=0):
    assert count(db, "training_items") == 1
    assert count(db, "unified_training_enrollments") == enrollments
    assert count(db, "unified_training_completions") == grades + assisted
    assert count(db, "training_attempts") == grades
    assert count(db, "evidence_mappings") == grades + 1
    # Equal row counts alone would miss receipts linked to the wrong owner,
    # card or review time. Verify all three joins as well.
    assert (
        db.connection.execute("""SELECT count(*) FROM unified_training_completions c
        JOIN training_attempts t ON t.id=c.training_attempt_id
        JOIN evidence_mappings m ON m.id=c.evidence_id
        JOIN unified_training_enrollments e ON e.attempt_id=c.attempt_id
        WHERE t.item_id=e.item_id AND m.observation_at=t.reviewed_at
        AND m.subject=e.subject AND m.source_provenance='training_attempt'""").fetchone()[0]
        == grades
    )
    _integrity(db)


def _integrity(db):
    assert db.connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert not db.connection.execute("PRAGMA foreign_key_check").fetchall()


def _schedule(db):
    return tuple(
        db.connection.execute("SELECT state,step,due,last_review FROM training_items").fetchone()
    )


def _forms(client, path):
    return [
        f
        for f in forms(get(client, path), START)
        if f.get("training") == "1" and f.get("version") == MISS_VERSION
    ]


def _scheduled(page):
    return [f for f in forms(page, START) if f.get("version") == MISS_VERSION and f.get("training")]


def _interrupt(db, patch, outcome):
    # Fail after the real scheduler write to exercise transaction rollback.
    # The worker must still leave one durable verification result for recovery.
    real = unified_capture_completion.review_item_in_transaction
    writes = []

    def fail(*args, **kwargs):
        writes.append(real(*args, **kwargs))
        raise RuntimeError("stop after saving the review")

    with patch.context() as fault:
        fault.setattr(unified_capture_completion, "review_item_in_transaction", fail)
        assert process(db, SUBJECT)["outcomes"] == {outcome: 1}
    assert len(writes) == 1
    assert count(db, "unified_training_completions") == count(db, "training_attempts") == 0
    assert process(db, SUBJECT)["processed"] == 0


def _state(db):
    return [
        [tuple(row) for row in db.connection.execute(f"SELECT * FROM {table} ORDER BY rowid")]
        for table in (
            "training_items",
            "training_attempts",
            "unified_training_enrollments",
            "unified_training_completions",
            "evidence_mappings",
            "objective_requests",
            "objective_results",
        )
    ]


def _link(page, label):
    (href,) = [
        href
        for href, text in re.findall(r'<a href="([^"]+)">([^<]+)</a>', page)
        if text.startswith(label)
    ]
    return unescape(href)
