"""Atomically record a qualified unified learning completion."""

import json
from datetime import datetime

from . import unified_capture_learning as default_policy
from .learner_identity import normalize_identity
from .training_review import _apply_review as review_item_in_transaction
from .training_transaction import training_transaction
from .unified_session_state import now, session_row
from .unified_source_current import require_current


def _evidence(db, row, fact, outcome, observed, policy):
    context = {
        "source": policy.SOURCE,
        "policy_version": policy.POLICY,
        "mapper_version": policy.MAPPER,
        **fact,
    }
    return db.connection.execute(
        """INSERT INTO evidence_mappings
        (position_id,skill,operation,outcome,confidence,source_facts_json,mapper_version,
         context_json,subject,observation_at,mapping_run_id,source_provenance)
        VALUES(NULL,?,?,?,1.0,'[]',?,?,?, ?,NULL,'training_attempt')""",
        (
            policy.SKILL,
            getattr(policy, "OPERATION", "execute"),
            outcome,
            policy.MAPPER,
            json.dumps(context, sort_keys=True),
            normalize_identity(row["subject"]),
            observed,
        ),
    ).lastrowid


def _save(db, row, item, event, fact, assisted, fingerprint, policy):
    outcome = "success" if fact["status"] == "correct" else "failure"
    evidence = rating = schedule = None
    if not assisted:
        evidence = _evidence(db, row, fact, outcome, event["created_at"], policy)
        rating = "good" if outcome == "success" else "again"
        schedule = review_item_in_transaction(
            db, item["item_id"], rating, reviewed_at=datetime.fromisoformat(event["created_at"])
        )
    due = db.connection.execute(
        "SELECT due FROM training_items WHERE id=?", (item["item_id"],)
    ).fetchone()[0]
    reason = "assisted_no_learning_update" if assisted else "unreviewed_evidence_recorded"
    response = {
        "outcome": outcome,
        "assistance": "assisted" if assisted else "unassisted",
        "reason": reason,
        "item_id": item["item_id"],
        "evidence_id": evidence,
        "rating": rating,
        "due": due,
        "policy_version": policy.POLICY,
    }
    db.connection.execute(
        "INSERT INTO unified_training_completions VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            row["attempt_id"],
            event["event_id"],
            evidence,
            schedule["attempt_id"] if schedule else None,
            policy.POLICY,
            policy.MAPPER,
            outcome,
            response["assistance"],
            reason,
            fingerprint,
            json.dumps(response, sort_keys=True),
            now(),
        ),
    )
    return response


def complete(db, attempt_id, subject, *, event_id=None, policy=default_policy):
    if db.compat32:
        raise ValueError("learning is unavailable in compatibility mode")
    with training_transaction(db):
        row = session_row(db, attempt_id, subject)
        require_current(db, row)
        item, event, fact, assisted, fingerprint = policy.proof(db, row, event_id)
        previous = db.connection.execute(
            "SELECT * FROM unified_training_completions WHERE attempt_id=?",
            (attempt_id,),
        ).fetchone()
        from . import unified_fork_learning

        # An exact replay remains valid across later review generations.
        # Both the worker and manual retry must pass this gate before _save.
        if policy is unified_fork_learning:
            from .unified_fork_receipt import checked
            from .unified_fork_schedule import authorize

            if previous:
                if (previous["event_id"], previous["request_hash"]) != (
                    event["event_id"],
                    fingerprint,
                ):
                    raise ValueError("fork receipt conflicts with the request")
                return checked(db, row, item["item_id"], previous)
            authorize(db, row, "recover", not assisted)
        if previous:
            if previous["request_hash"] != fingerprint:
                raise ValueError("completion conflicts with the recorded request")
            return json.loads(previous["response_json"])
        from .unified_promotion_schedule import SOURCES, authorize

        # Historical receipts remain replayable after later reviews.
        if policy.SOURCE in SOURCES:
            authorize(db, row, item["item_id"], event)
        return _save(db, row, item, event, fact, assisted, fingerprint, policy)
