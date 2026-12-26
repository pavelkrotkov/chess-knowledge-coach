"""Check saved execution grades independently of the card's current generation."""

import json

from . import unified_fork_learning as policy
from .mastery_time import parse_utc
from .mastery_unified_training import training_context


def timestamp(value):
    parsed = parse_utc(value)
    if parsed is None:
        raise ValueError("missing fork time")
    return parsed


def _grade(db, row, receipt):
    evidence = db.connection.execute(
        "SELECT * FROM evidence_mappings WHERE id=?", (receipt["evidence_id"],)
    ).fetchone()
    if evidence is None or evidence["source_provenance"] != "training_attempt":
        raise ValueError("missing fork evidence")
    # This replays the objective proof and verifies the linked item,
    # evidence context, grade, request fingerprint and answer timestamps.
    context, _ = training_context(db, evidence)
    if not context or context["attempt_id"] != row["attempt_id"]:
        raise ValueError("invalid fork grade")
    return "good" if receipt["outcome"] == "success" else "again"


def _assisted(db, row, receipt):
    _, _, fact, assisted, fingerprint = policy.proof(db, row, receipt["event_id"])
    outcome = "success" if fact["status"] == "correct" else "failure"
    if not assisted or (
        receipt["request_hash"],
        receipt["outcome"],
        receipt["reason"],
        receipt["training_attempt_id"],
        receipt["evidence_id"],
    ) != (fingerprint, outcome, "assisted_no_learning_update", None, None):
        raise ValueError("invalid assisted receipt")


def checked(db, row, item_id, receipt):
    if (receipt["policy_version"], receipt["mapper_version"]) != (policy.POLICY, policy.MAPPER):
        raise ValueError("fork policy changed")
    if receipt["assistance"] == "assisted":
        _assisted(db, row, receipt)
        rating = None
    else:
        rating = _grade(db, row, receipt)
    result = json.loads(receipt["response_json"])
    timestamp(result["due"])
    expected = {
        key: receipt[key]
        for key in ("outcome", "assistance", "reason", "evidence_id", "policy_version")
    }
    if result != {**expected, "item_id": item_id, "rating": rating, "due": result["due"]}:
        raise ValueError("fork response changed")
    return result
