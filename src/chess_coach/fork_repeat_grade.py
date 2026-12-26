"""Read one settled owned fork grade through its original verification event."""

import json
import re

from .evidence_review_state import _summary, evidence_row
from .mastery_time import parse_utc
from .mastery_unified_training import training_context
from .unified_source_current import snapshot_hash
from .unified_training_owned_fork import binding


def instant(value):
    # fromisoformat alone fills missing seconds and silently truncates long fractions.
    # It also normalizes invalid offset minutes (e.g. +00:60) to an hour.
    if not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)",
        value,
        re.ASCII,
    ):
        raise ValueError("imprecise time")
    time = parse_utc(value)
    if time is None:
        raise ValueError("invalid time")
    return time


def _receipt(db, attempt):
    record = db.connection.execute(
        """SELECT c.*, e.created_at AS enrolled, e.item_id, v.created_at AS answered,
                  q.requested_at, r.completed_at, t.rating, t.reviewed_at
           FROM unified_training_completions c
           JOIN unified_training_enrollments e USING(attempt_id)
           JOIN unified_session_events v USING(attempt_id,event_id)
           JOIN objective_requests q USING(attempt_id,event_id)
           JOIN objective_results r USING(attempt_id,event_id)
           JOIN training_attempts t ON t.id=c.training_attempt_id AND t.item_id=e.item_id
           WHERE c.attempt_id=? AND v.kind='move'""",
        (attempt,),
    ).fetchone()
    if not record or not record["event_id"]:
        raise ValueError("missing fork receipt")
    response = json.loads(record["response_json"])
    fields = (
        "outcome",
        "assistance",
        "reason",
        "item_id",
        "evidence_id",
        "rating",
        "policy_version",
    )
    expected = {name: record[name] for name in fields}
    expected["due"] = response["due"]
    # The writer saves canonical sorted JSON. Reject duplicate keys and ambiguous types.
    if json.dumps(expected, sort_keys=True) != record["response_json"]:
        raise ValueError("inconsistent fork receipt")
    return record, instant(response["due"])


def _verified(db, receipt, answer):
    evidence = _summary(evidence_row(db, receipt["evidence_id"]))
    if (evidence["source_provenance"], evidence["position_id"], evidence["mapping_run_id"]) != (
        "training_attempt",
        None,
        None,
    ) or evidence["review_status"] not in {"accepted", "unreviewed"}:
        raise ValueError("invalid training evidence")
    if not instant(evidence["observation_at"]) == answer == instant(receipt["reviewed_at"]):
        raise ValueError("conflicting observation times")
    # This rechecks the current source, enrollment and policy.proof(event_id),
    # including assistance, request fingerprint, mapper, outcome and review.
    context, error = training_context(db, evidence)
    if error or context["attempt_id"] != receipt["attempt_id"]:
        raise ValueError("invalid grade lineage")
    return context["prompt_fen"]


def source(db, row):
    data = json.loads(row["provenance_json"])
    snapshot = {key: row[key] for key in ("prompt_fen", "learner_color", "objective")}
    snapshot["lines"] = [" ".join(line) for line in json.loads(row["lines_json"])]
    snapshot["provenance"] = data
    if (
        snapshot_hash(snapshot) != row["snapshot_hash"]
        or str(data["evidence_id"]) != row["source_key"]
    ):
        raise ValueError("session changed")
    evidence = evidence_row(db, data["evidence_id"])
    if evidence["position_id"] != data["position_id"]:
        raise ValueError("source decision changed")
    return {"game_id": evidence["game_id"], "position_id": evidence["position_id"]}


def grade(db, row, cutoff):
    if binding(db, row) is None:
        raise ValueError("invalid owned fork")
    receipt, due = _receipt(db, row["attempt_id"])
    start = instant(row["started_at"])
    enrolled, answer, requested, result, settled = (
        instant(receipt[key])
        for key in ("enrolled", "answered", "requested_at", "completed_at", "created_at")
    )
    if not start <= enrolled <= answer <= requested <= result <= settled <= cutoff or due <= answer:
        raise ValueError("invalid attempt chronology")
    return {
        "attempt": row["attempt_id"],
        "prompt": _verified(db, receipt, answer),
        "start": start,
        "answer": answer,
        "settled": settled,
        "due": due,
        "success": receipt["outcome"] == "success",
    }
