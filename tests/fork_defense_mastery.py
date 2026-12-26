"""Review the game source behind a cached, deduplicated prevention score."""

import sqlite3
from contextlib import closing, contextmanager
from datetime import timedelta

import pytest

from chess_coach import evidence_review, evidence_review_effects, fact_run_apply, fork_detector
from chess_coach.db import Database
from chess_coach.evidence_review import review_evidence
from chess_coach.fact_runs import record_fact_run
from chess_coach.fork_defense_contract import MAPPER, PRODUCER, SCOPE
from chess_coach.mapping_invalidation import supersede_mapping
from chess_coach.mapping_runs import record_mapping_run_in_transaction
from chess_coach.mapping_transaction import mapping_transaction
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


def cached_score(db, evidence, patch):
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
    return mirrored, third, executed


def source_review(db, evidence, patch):
    mirrored, third, executed = cached_score(db, evidence, patch)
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
    run = db.connection.execute(
        "SELECT mapping_run_id FROM evidence_mappings WHERE id=?", (unused,)
    ).fetchone()[0]
    supersede_mapping(db, run)
    db.connection.commit()
    review(db, unused)
    changes = db.connection.total_changes
    supersede_mapping(db, run)
    assert db.connection.total_changes == changes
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


def replace_facts(db):
    return record_fact_run(
        db,
        position_id=1,
        producer=PRODUCER,
        detector_version="fresh",
        input_data={"analysis": "replacement"},
        facts=[],
    )


def lineage(db, evidence):
    return tuple(
        db.connection.execute(
            """SELECT e.human_validated, m.status, l.active, d.status
        FROM evidence_mappings e JOIN mapping_runs m ON m.id=e.mapping_run_id
        JOIN evidence_fact_links l ON l.evidence_id=e.id
        JOIN detector_facts f ON f.id=l.fact_id JOIN detector_runs d ON d.id=f.run_id
        WHERE e.id=?""",
            (evidence,),
        ).fetchone()
    )


def event_counts(db):
    return count(db, "mastery_events"), count(db, "evidence_review_events")


@contextmanager
def narrow_reads(db):
    # Fail even if a small fixture happens to keep allocations low.
    forbidden = {
        "evidence_mappings": {"context_json", "source_facts_json", "source_provenance"},
        "evidence_review_events": {"actor", "rationale", "reviewed_at"},
        "mapping_runs": {"input_json"},
        "detector_runs": {"input_json"},
        "detector_facts": {"payload_json"},
    }

    def guard(action, table, column, *_):
        if action == sqlite3.SQLITE_READ and column in forbidden.get(table, ()):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    db.connection.set_authorizer(guard)
    try:
        yield
    finally:
        db.connection.set_authorizer(None)


def remap(db, position):
    with mapping_transaction(db):
        return record_mapping_run_in_transaction(
            db,
            position_id=position,
            producer=MAPPER,
            mapper_version="fresh",
            subject=LEARNER,
            operation="prevent",
            scope_key=SCOPE,
            input_data={"analysis": "replacement"},
            mappings=[],
        )


def check_mapping_replacement(db, evidence, patch):
    # Replace only the mapping, including when exact event support is out of budget.
    for limit in (None, "LOOKUP_WINDOW", "SUPPORT_LIMIT"):
        with (
            patch.context() as bounded,
            pytest.raises(RuntimeError, match="rollback mapping"),
            mapping_transaction(db),
        ):
            if limit:
                bounded.setattr(evidence_review_effects, limit, 0)
            remap(db, 1)
            assert lineage(db, evidence) == (0, "superseded", 0, "active")
            assert stale_keys(db) == {(LEARNER, "fork", "prevent")}
            raise RuntimeError("rollback mapping")
        assert lineage(db, evidence) == (0, "active", 1, "active") and not stale_keys(db)


def source_replacement(db, evidence, patch):
    mirrored, third, executed = cached_score(db, evidence, patch)
    active = (0, "active", 1, "active")
    retired = (0, "superseded", 0, "superseded")
    affected = {(LEARNER, "fork", "prevent")}
    events = event_counts(db)
    assert lineage(db, evidence) == active and not stale_keys(db)

    def fail_after_retirement(*args, **kwargs):
        assert lineage(db, evidence) == retired
        assert stale_keys(db) == affected
        raise RuntimeError("rollback detector")

    with closing(Database(db.path)) as reader:
        check_mapping_replacement(db, evidence, patch)
        with patch.context() as fault:
            fault.setattr(fact_run_apply, "insert_run", fail_after_retirement)
            with pytest.raises(RuntimeError, match="rollback detector"):
                replace_facts(db)
        assert lineage(reader, evidence) == active and not stale_keys(reader)
        assert event_counts(reader) == events
        with narrow_reads(db):
            result = replace_facts(db)
        assert result["fact_ids"] == [] and not result["replayed"]
        assert lineage(reader, evidence) == retired
        assert stale_keys(reader) == affected
        changes = db.connection.total_changes
        assert replace_facts(db) == {**result, "replayed": True}
        assert db.connection.total_changes == changes
        assert event_counts(reader) == events
    after = score(db)
    assert after["exclusions"]["invalid_training_lineage"] == 2
    assert after["supporting_evidence_ids"] == [mirrored, third]
    assert after["context_count"] == 2 and after["mastery"] is None
    assert score(db, "execute")["supporting_evidence_ids"] == [executed]


def direct_replacement(db, evidence, patch):
    mirrored, third, executed = cached_score(db, evidence, patch)
    duplicate = another(db, 6)
    with patch.context() as earlier:
        earlier.setattr(Clock, "at", Clock.at - timedelta(minutes=20))
        review(db, grade(db, duplicate, "duplicate"))
    before = score(db)
    assert before["exclusions"]["duplicate_context"] == 2
    assert not db.connection.execute(
        "SELECT 1 FROM evidence_review_events WHERE evidence_id IN (?,?)", (evidence, duplicate)
    ).fetchone()
    position = db.connection.execute(
        "SELECT position_id FROM evidence_mappings WHERE id=?", (duplicate,)
    ).fetchone()[0]
    with narrow_reads(db):
        remap(db, position)
    assert lineage(db, duplicate) == (0, "superseded", 0, "active")
    assert not stale_keys(db)
    assert score(db)["supporting_evidence_ids"] == before["supporting_evidence_ids"]
    events = event_counts(db)
    with closing(Database(db.path)) as reader:
        check_mapping_replacement(db, evidence, patch)
        assert lineage(reader, evidence) == (0, "active", 1, "active")
        assert not stale_keys(reader)
        with narrow_reads(db):
            result = remap(db, 1)
        assert result["evidence_ids"] == [] and not result["replayed"]
        assert lineage(reader, evidence) == (0, "superseded", 0, "active")
        assert stale_keys(reader) == {(LEARNER, "fork", "prevent")}
        changes = db.connection.total_changes
        assert remap(db, 1) == {**result, "replayed": True}
        assert db.connection.total_changes == changes and event_counts(reader) == events
    after = score(db)
    assert after["exclusions"]["invalid_training_lineage"] == 3
    assert after["supporting_evidence_ids"] == [mirrored, third]
    assert after["mastery"] is None
    assert score(db, "execute")["supporting_evidence_ids"] == [executed]
