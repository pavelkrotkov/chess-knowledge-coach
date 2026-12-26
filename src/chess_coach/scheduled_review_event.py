"""Bind the exact recorded terminal move and observation without replaying a grade."""

import json

from .scheduled_review_history import timestamp
from .training_feedback_request import validate_request
from .unified_training_item import SOURCE


def _event(points, row):
    # The composite primary key identifies one immutable move, even if an
    # event ID occurs in many sessions. Recompute the producer's request hash.
    points.charge(1)
    event = points.db.connection.execute(
        """SELECT kind,submitted_move,created_at,response_json FROM unified_session_events
        WHERE attempt_id=? AND event_id=?""",
        (row["attempt_id"], row["event_id"]),
    ).fetchone()
    owner, fingerprint = validate_request(
        row["attempt_id"], row["event_id"], event["submitted_move"], row["item_id"], row["subject"]
    )
    if (event["kind"], owner, fingerprint) != ("move", row["owner"], row["request_hash"]):
        raise ValueError("different completion event")
    response = json.loads(event["response_json"])
    fields = (
        "attempt_id",
        "source_type",
        "source_version",
        "learner_color",
        "objective",
        "started_at",
        "finished_at",
        "hints_used",
        "status",
    )
    if any(response[key] != row[key] for key in fields) or response["fen"] != row["current_fen"]:
        raise ValueError("different session state")
    if response.get("source_key", row["source_key"]) != row["source_key"]:
        raise ValueError("different exercise")
    if row["status"] == "active" or response["feedback"] == "illegal":
        raise ValueError("no accepted answer")
    return event["created_at"]


def _answer_time(row, created):
    # Corpus scheduling uses finished_at. Worker-backed and public policies
    # schedule at the event time. Both can precede a retried receipt.
    start, enrolled, finish, event, recorded = map(
        timestamp,
        (row["started_at"], row["enrolled"], row["finished_at"], created, row["recorded"]),
    )
    if not start <= enrolled <= finish <= event <= recorded:
        raise ValueError("inconsistent completion times")
    return finish if row["source_type"] == "corpus" else event


def evidence_for(points, row, item, when):
    points.charge(1)
    evidence = points.db.connection.execute(
        """SELECT subject,skill,operation,source_provenance,outcome,mapper_version,
        observation_at,context_json FROM evidence_mappings WHERE id=?""",
        (row["evidence_id"],),
    ).fetchone()
    expected = (
        row["owner"],
        item["skill"],
        item["operation"],
        "training_attempt",
        row["outcome"],
        row["mapper_version"],
        when.isoformat(),
    )
    if tuple(evidence)[:7] != expected:
        raise ValueError("different observation")
    # The evidence mapper alone cannot disambiguate the enrolled family.
    context = json.loads(evidence["context_json"])
    source = "unified_corpus_mate" if item["source_type"] == SOURCE else item["source_type"]
    if (context["source"], context["policy_version"], context["mapper_version"]) != (
        source,
        row["policy_version"],
        row["mapper_version"],
    ):
        raise ValueError("different evidence policy")


def accepted_time(points, row):
    return _answer_time(row, _event(points, row))
