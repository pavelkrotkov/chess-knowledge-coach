"""Validate a completion against its accepted move and actual FSRS write."""

import json

from flask import current_app, has_request_context
from fsrs import Scheduler

from .scheduled_review_event import accepted_time, evidence_for
from .scheduled_review_history import timestamp
from .scheduled_review_sources import LABELS, binding
from .training_scheduler import SCHEDULER_VERSION, scheduler_config

CONFIG = json.dumps(scheduler_config(Scheduler(enable_fuzzing=False)), sort_keys=True)


def _schedule(row, item, attempt, when):
    config = (SCHEDULER_VERSION, CONFIG)
    if (item["scheduler_version"], item["scheduler_config_json"]) != config:
        raise ValueError("scheduler changed")
    rating = {"success": "good", "failure": "again"}[row["outcome"]]
    if tuple(attempt) != (
        row["training_attempt_id"],
        row["item_id"],
        rating,
        when.isoformat(),
        *config,
    ):
        raise ValueError("different scheduler attempt")
    return rating


def _response(row, assisted, rating):
    reason = "assisted_no_learning_update" if assisted else "unreviewed_evidence_recorded"
    assistance = "assisted" if assisted else "unassisted"
    if (row["assistance"], row["reason"]) != (assistance, reason):
        raise ValueError("inconsistent assistance")
    # Both producers persist sorted JSON. Require the original types and
    # reject duplicate keys, missing due and legacy payloads.
    due = json.loads(row["response_json"])["due"]
    expected = {
        key: row[key]
        for key in ("item_id", "policy_version", "outcome", "evidence_id", "assistance", "reason")
    }
    if (
        json.dumps(expected | {"rating": rating, "due": due}, sort_keys=True)
        != row["response_json"]
    ):
        raise ValueError("inconsistent receipt")
    return timestamp(due)


def _address(attempt):
    if not isinstance(attempt, str) or not 0 < len(attempt) <= 256:
        raise ValueError("invalid attempt")
    if "/" in attempt or attempt in {".", ".."}:
        # The receipt blueprint can register a lossless alternate route.
        # Ask its URL builder whether this identity still needs a literal
        # segment. The template uses the same endpoint and original ID.
        values = {"attempt": attempt}
        if has_request_context():
            current_app.inject_url_defaults("unified_practice.show_page", values)
        if "attempt" in values:
            raise ValueError("unaddressable session")
    return attempt


def completion(points, subject, row, attempts):
    attempt = _address(row["attempt_id"])
    item = binding(points, row, subject)
    when = accepted_time(points, row)
    if row["hints_used"] > 0:
        if row["training_attempt_id"] is not None or row["evidence_id"] is not None:
            raise ValueError("assisted schedule")
        _response(row, True, None)
        return None
    rating = _schedule(row, item, attempts[row["training_attempt_id"]], when)
    evidence_for(points, row, item, when)
    due = _response(row, False, rating)
    if due <= when or row["hints_used"] != 0:
        raise ValueError("invalid review")
    return {"attempt": attempt, "family": LABELS[item["skill"]], "when": when, "due": due}
