"""Review the game source behind a cached, deduplicated prevention score."""

from datetime import timedelta

import pytest

from chess_coach import evidence_review, evidence_review_effects, fork_detector
from chess_coach.evidence_review import review_evidence
from chess_coach.mapping_invalidation import supersede_mapping
from chess_coach.mastery import update_mastery
from chess_coach.objective_fork_contract import MISS_VERSION
from chess_coach.objective_fork_defense_contract import VERSION
from chess_coach.objective_worker import process
from chess_coach.unified_session_events import submit
from chess_coach.unified_sessions import start
from chess_coach.unified_training_complete import complete
from tests.fork_defense_history import another, source
from tests.fork_defense_schedule import LEARNER, Clock, count
from tests.objective_fork_support import owned_fork
from tests.test_fork_defense_pipeline import make_game


def grade(db, key, attempt, move="a1b1", version=VERSION):
    start(
        db,
        attempt_id=attempt,
        subject=LEARNER,
        source_type="own-game",
        version=version,
        key=str(key),
        training=True,
    )
    submit(db, attempt, LEARNER, event_id="answer", move=move)
    assert process(db, LEARNER)["outcomes"] == {"correct": 1}
    return complete(db, attempt, LEARNER)["evidence_id"]


def review(db, key, decision="accept"):
    return review_evidence(db, int(key), decision=decision, actor="fixture")


def score(db, operation="prevent"):
    return update_mastery(db, subject=LEARNER, skill="fork", operation=operation, as_of=Clock.at)


def stale_keys(db):
    return {
        tuple(row)
        for row in db.connection.execute(
            "SELECT subject,skill,operation FROM mastery_states WHERE is_stale=1"
        )
    }


def fixture_pgn(db):
    try:
        return db.connection.execute("SELECT pgn FROM games WHERE id=1").fetchone()[0]
    finally:
        db.close()


def source_review(db, evidence, patch):
    older = grade(db, evidence, "older")
    patch.setattr(Clock, "at", Clock.at + timedelta(minutes=10))
    newer = grade(db, evidence, "newer")
    with patch.context() as mirror:
        black = source(db, fixture_pgn(make_game(":memory:", mirror, black=True)[0]))
    original = db.connection.execute("SELECT pgn FROM games WHERE id=1").fetchone()[0]
    variant = source(db, original.replace("1n6/8/7P", "1n6/7P/8"))
    mirrored = grade(db, black, "black", "a8b8")
    third = grade(db, variant, "variant")
    with patch.context() as execution:
        key = source(db, fixture_pgn(owned_fork(":memory:", execution, "f6g5")[0]), fork_detector)
    executed = grade(db, key, "execution", "b5c7", MISS_VERSION)
    unused = another(db, 5)
    uncounted = grade(db, unused, "same-prompt")
    for observation in (newer, older, mirrored, third, executed):
        review(db, observation)
    before = score(db)
    assert before["context_count"] == 3 and before["mastery"] == 1.0
    assert before["supporting_evidence_ids"] == [newer, mirrored, third]
    assert before["exclusions"]["duplicate_context"] == 1
    assert score(db, "execute")["supporting_evidence_ids"] == [executed]

    check_unrelated(db, unused, uncounted, newer, before["policy_version"])
    check_rollback(db, evidence, patch)

    review(db, evidence, "reject")
    assert stale_keys(db) == {(LEARNER, "fork", "prevent")}
    after = score(db)
    assert after["exclusions"]["invalid_training_lineage"] == 2
    assert after["supporting_evidence_ids"] == [mirrored, third]
    assert after["context_count"] == 2 and after["mastery"] is None
    assert score(db, "execute")["supporting_evidence_ids"] == [executed]

    # Once the January game ages out, a fresh attempt on the accepted
    # source counts. Reacceptance changes its snapshot even with validation true.
    patch.setattr(Clock, "at", Clock.at + timedelta(days=30))
    review(db, evidence)
    fresh = grade(db, evidence, "accepted-source")
    review(db, fresh)
    assert score(db)["supporting_evidence_ids"] == [mirrored, third, fresh]
    assert (LEARNER, "fork", "prevent") not in stale_keys(db)
    review(db, evidence)
    assert (LEARNER, "fork", "prevent") in stale_keys(db)
    assert score(db)["supporting_evidence_ids"] == [mirrored, third]


def check_unrelated(db, unused, uncounted, newer, policy):
    # Cache sentinels for the other owner, skill and operation.
    db.connection.executemany(
        """INSERT INTO mastery_states(subject,skill,operation,mastery,uncertainty,
        evidence_weight,updated_at,model_version,is_stale) VALUES (?,?,?,1,0,3,?,?,0)""",
        [
            (owner, skill, op, Clock.at.isoformat(), policy)
            for owner, skill, op in [
                ("other", "fork", "prevent"),
                (LEARNER, "pin", "prevent"),
                (LEARNER, "fork", "execute"),
            ]
        ],
    )
    db.connection.commit()
    review(db, uncounted, "reject")
    review(db, unused, "reject")
    supersede_mapping(
        db,
        db.connection.execute(
            "SELECT mapping_run_id FROM evidence_mappings WHERE id=?", (unused,)
        ).fetchone()[0],
    )
    db.connection.commit()
    review(db, unused)
    review(db, newer)
    assert not stale_keys(db)


def check_rollback(db, evidence, patch):
    events = count(db, "evidence_review_events")

    def fail_after_update(*args):
        assert stale_keys(db) == {(LEARNER, "fork", "prevent")}
        raise RuntimeError("rollback review")

    with patch.context() as fault:
        fault.setattr(evidence_review, "inspect_evidence", fail_after_update)
        with pytest.raises(RuntimeError, match="rollback review"):
            review(db, evidence, "reject")
    assert count(db, "evidence_review_events") == events and not stale_keys(db)

    # A displaced event or oversized support list must never hide a dependency.
    for limit in ("LOOKUP_WINDOW", "SUPPORT_LIMIT"):
        with patch.context() as bounded:
            bounded.setattr(evidence_review_effects, limit, 0)
            db.connection.execute("BEGIN")
            try:
                review(db, evidence, "reject")
                assert stale_keys(db) == {(LEARNER, "fork", "prevent")}
            finally:
                db.connection.rollback()
        assert not stale_keys(db)
