"""One outstanding scheduled attempt per exact anchored-defense card."""

import json

from .learner_identity import normalize_identity
from .mastery_time import parse_utc
from .objective_contract import OWNED_HISTORY
from .objective_fork_defense_contract import OBJECTIVE, VERSION
from .objective_fork_defense_contract import is_source as anchored
from .unified_session_state import now
from .unified_training_item import source_ref

SOURCE = "unified_owned_fork_defense"


def is_source(row):
    if not anchored(row):
        return False
    data = json.loads(row["provenance_json"])
    return (
        data.get("objective_version") == OBJECTIVE
        and data.get("history_mode") == OWNED_HISTORY
        and data.get("threat_origin") == "positional_before_played"
        and str(data.get("evidence_id")) == row["source_key"]
    )


def card(db, subject, key, fingerprint):
    return db.connection.execute(
        """SELECT id,due FROM training_items WHERE source_type=? AND source_ref=?
        AND skill='fork' AND operation='prevent'""",
        (SOURCE, source_ref(subject, VERSION, key, fingerprint)),
    ).fetchone()


def _history(db, fen, item_id, subject, before):
    # Enrollment has no item index. Seek by prompt and cap the input *before*
    # joining by attempt. Rowid breaks ties even on a frozen clock.
    return db.connection.execute(
        """WITH recent AS MATERIALIZED (
          SELECT rowid AS seq,attempt_id,subject,status FROM unified_sessions
          INDEXED BY idx_recognition_unified_prompt
          WHERE prompt_fen=? AND rowid < COALESCE(
            (SELECT rowid FROM unified_sessions WHERE attempt_id=?),9223372036854775807)
          ORDER BY rowid DESC LIMIT 256)
        SELECT s.attempt_id,s.subject,s.status,c.attempt_id AS completed,c.training_attempt_id
        FROM recent s CROSS JOIN unified_training_enrollments e ON e.attempt_id=s.attempt_id
        LEFT JOIN unified_training_completions c ON c.attempt_id=s.attempt_id
        WHERE e.item_id=? AND e.subject=? ORDER BY s.seq DESC""",
        (fen, before, item_id, normalize_identity(subject)),
    )


def previous(db, row, item_id):
    rows = _history(db, row["prompt_fen"], item_id, row["subject"], row["attempt_id"])
    return next(
        (
            r["attempt_id"]
            for r in rows
            if r["training_attempt_id"] and r["subject"] == row["subject"]
        ),
        None,
    )


def outstanding(db, fen, item_id, subject, *, before=None):
    # Admission is serialized, so only the newest enrollment can be open.
    last = _history(db, fen, item_id, subject, before).fetchone()
    if last is None:
        raise ValueError("cannot establish the latest defense enrollment")
    if last["completed"]:
        return None
    request = db.connection.execute(
        """SELECT r.result_json FROM objective_requests q LEFT JOIN objective_results r
        ON r.attempt_id=q.attempt_id AND r.event_id=q.event_id
        WHERE q.attempt_id=? ORDER BY q.rowid DESC LIMIT 1""",
        (last["attempt_id"],),
    ).fetchone()
    # Unresolved (including cancelled) is terminal. Correct without a receipt
    # still needs the learning transaction, even after the queue is drained.
    if request and request[0] and json.loads(request[0]).get("status") == "unresolved":
        return None
    return last


def due(item):
    when = parse_utc(item["due"])
    current = parse_utc(now())
    return when is not None and current is not None and when <= current


def admit(db, row):
    # Called from start's BEGIN IMMEDIATE, before creating an item or enrollment.
    item = card(db, row["subject"], row["source_key"], row["snapshot_hash"])
    if item and (
        not due(item)
        or outstanding(db, row["prompt_fen"], item["id"], row["subject"], before=row["attempt_id"])
    ):
        raise ValueError("scheduled defense already open or not due")
