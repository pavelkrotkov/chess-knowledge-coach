"""Preserve accepted evidence when a verified fork is replayed or replaced."""

from datetime import UTC, datetime

from chess_coach.evidence_review import inspect_evidence, review_evidence
from chess_coach.fork_detector import process_decision
from chess_coach.mastery_eligibility import eligible_contexts
from tests.test_fork_pipeline import LEARNER


def replay(db, evidence_id, monkeypatch):
    # An identical replay must reuse the accepted proof and mapping. Make a
    # second detector pass fail loudly if it invokes the engine proof again.
    evidence = inspect_evidence(db, evidence_id)
    assert (
        evidence["review_status"] == "unreviewed"
        and evidence["fork_source_currentness"] == "current"
    )
    review_evidence(db, evidence_id, decision="accept", actor="fixture_reviewer")
    from chess_coach import fork_detector

    original = fork_detector.observe
    monkeypatch.setattr(
        fork_detector, "observe", lambda *args: (_ for _ in ()).throw(AssertionError("proof reran"))
    )
    replay = process_decision(db, 1, LEARNER)
    monkeypatch.setattr(fork_detector, "observe", original)
    assert replay["replayed"] and replay["evidence_ids"] == [evidence_id]
    eligible, excluded = eligible_contexts(db, LEARNER, "fork", "execute", datetime.now(UTC))
    assert len(eligible) == 1 and eligible[0]["outcome"] == "failure" and not excluded


def supersede(db, evidence_id, monkeypatch):
    # A revised engine score invalidates the checked source. The old review
    # stays attached to the original evidence when the detector runs again.
    db.connection.execute(
        "UPDATE decision_analysis_lines SET score_value=score_value+1 WHERE position_id=1 AND role=?",
        ("best",),
    )
    db.connection.commit()
    assert inspect_evidence(db, evidence_id)["fork_source_currentness"] == "stale"
    eligible, excluded = eligible_contexts(db, LEARNER, "fork", "execute", datetime.now(UTC))
    assert not eligible and excluded["fork_family_unvalidated"] == 1
    second = process_decision(db, 1, LEARNER)
    assert second["evidence_ids"] != [evidence_id]
    assert inspect_evidence(db, evidence_id)["review_status"] == "accepted"
    assert inspect_evidence(db, evidence_id)["lifecycle_status"] == "superseded"

    _restore(db, evidence_id, second, monkeypatch)


def _restore(db, evidence_id, second, monkeypatch):
    # Restoring the real prior source makes the writer reactivate its original
    # input with a new identity; the accepted old review remains historical.
    db.connection.execute(
        "UPDATE decision_analysis_lines SET score_value=score_value-1 WHERE position_id=1 AND role=?",
        ("best",),
    )
    db.connection.commit()
    restored = process_decision(db, 1, LEARNER)
    restored_id = restored["evidence_ids"][0]
    assert restored_id not in (evidence_id, second["evidence_ids"][0])
    import chess_coach.fork_observation as fork_observation
    from chess_coach.material_opportunity_source import load_source

    assert "reactivation" in load_source(db, restored["detector_run_id"])
    with monkeypatch.context() as guard:
        guard.setattr(
            fork_observation,
            "fork_proof",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("proof reran")),
        )
        assert inspect_evidence(db, restored_id)["fork_source_currentness"] == "current"
    assert inspect_evidence(db, evidence_id)["review_status"] == "accepted"
