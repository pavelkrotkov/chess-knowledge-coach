"""Bind an anchored-defense grade to its immutable request, reply and history."""

import json

from .learner_identity import normalize_identity
from .mate_assessment_events import replay as observed_events
from .objective_current import current
from .objective_events import assistance as recorded_assistance
from .objective_fork_defense_result import correct
from .objective_history_dispatch import replay
from .objective_provenance import SECONDS, provenance
from .training_feedback_request import validate_request
from .unified_defense_schedule import SOURCE as SOURCE
from .unified_defense_schedule import card, is_source
from .unified_fork_learning_events import answer, assistance

SKILL = "fork"
OPERATION = "prevent"
POLICY = "unified-owned-fork-defense-schedule-v1"
MAPPER = "unified-owned-fork-defense-evidence-v1"


def _binding(db, row):
    item = db.connection.execute(
        "SELECT item_id,subject FROM unified_training_enrollments WHERE attempt_id=?",
        (row["attempt_id"],),
    ).fetchone()
    if not item or item["subject"] != normalize_identity(row["subject"]) or not is_source(row):
        raise ValueError("defense training enrollment unavailable")
    expected = card(db, row["subject"], row["source_key"], row["snapshot_hash"])
    if not expected or expected["id"] != item["item_id"]:
        raise ValueError("defense training item changed")
    return item


def _verified(db, row, request, events, detail):
    board, move = replay(db, row, events, request)
    if not isinstance(detail, dict) or not isinstance(detail.get("limits"), dict):
        raise ValueError("defense verification unavailable")
    seconds = detail["limits"].get("compute_timeout_seconds")
    if type(seconds) not in (int, float) or not 0 < seconds <= SECONDS:
        raise ValueError("defense verification bounds unavailable")
    base = provenance(request, seconds)
    base["assistance"] = recorded_assistance(events[:-1])
    # Rebuild the exact result envelope (including move, history, verifier and
    # proof limits) without running another search or accepting a bare verdict.
    if detail != correct(board, move, seconds, base):
        raise ValueError("defense verification does not match the recorded answer")
    return assistance(detail, observed_events(db, row))


def proof(db, row, event_id=None):
    event = answer(db, row, event_id)
    request = db.connection.execute(
        "SELECT * FROM objective_requests WHERE attempt_id=? AND event_id=?",
        (row["attempt_id"], event["event_id"]),
    ).fetchone()
    if request is None:
        raise ValueError("defense request unavailable")
    return checked_proof(db, request, *current(db, request))


def checked_proof(db, request, row, events):
    item = _binding(db, row)
    event = answer(db, row, request["event_id"])
    result = db.connection.execute(
        "SELECT result_json FROM objective_results WHERE attempt_id=? AND event_id=?",
        (row["attempt_id"], event["event_id"]),
    ).fetchone()
    if not result:
        raise ValueError("defense verification pending")
    detail = json.loads(result[0])
    assisted = _verified(db, row, request, events, detail)
    _, fingerprint = validate_request(
        row["attempt_id"],
        event["event_id"],
        event["submitted_move"],
        item["item_id"],
        row["subject"],
    )
    return item, event, detail, assisted, fingerprint
