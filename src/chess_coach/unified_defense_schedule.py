"""One outstanding scheduled attempt per exact anchored-defense card."""

import json

from .mastery_time import parse_utc
from .objective_contract import OWNED_HISTORY
from .objective_fork_defense_contract import OBJECTIVE, VERSION
from .objective_fork_defense_contract import is_source as anchored
from .unified_defense_history import find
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


def previous(db, row, item_id, cursor=None):
    attempt, more = find(
        db, row["prompt_fen"], item_id, row["subject"], before=row["attempt_id"], cursor=cursor
    )
    if attempt:
        owned = db.connection.execute(
            "SELECT 1 FROM unified_sessions WHERE attempt_id=? AND subject=?",
            (attempt, row["subject"]),
        ).fetchone()
        if not owned:
            return None, None
    return attempt, more


def outstanding(db, fen, item_id, subject, *, cursor=None, creating=None):
    attempt, more = find(db, fen, item_id, subject, cursor=cursor, creating=creating)
    if more:
        return None, more
    if not attempt:
        raise ValueError("cannot establish the latest defense enrollment")
    return unfinished(db, attempt), None


def unfinished(db, attempt):
    last = db.connection.execute(
        """SELECT s.attempt_id,s.subject,s.status,s.started_at,c.attempt_id AS completed
        FROM unified_sessions s LEFT JOIN unified_training_completions c USING(attempt_id)
        WHERE s.attempt_id=?""",
        (attempt,),
    ).fetchone()
    if last is None:
        raise ValueError("missing defense session")
    if last["completed"]:
        return None
    # A defense has one terminal answer. Ambiguous results must not release
    # the card. Read at most two indexed requests without sorting the prefix.
    requests = db.connection.execute(
        """SELECT r.result_json FROM objective_requests q LEFT JOIN objective_results r
        ON r.attempt_id=q.attempt_id AND r.event_id=q.event_id
        WHERE q.attempt_id=? LIMIT 2""",
        (last["attempt_id"],),
    ).fetchall()
    request = requests[0] if len(requests) == 1 else None
    # Unresolved (including cancelled) is terminal. Correct without a receipt
    # still needs the learning transaction, even after the queue is drained.
    if request and request[0] and json.loads(request[0]).get("status") == "unresolved":
        return None
    return last


def due(item):
    when = parse_utc(item["due"])
    current = parse_utc(now())
    return when is not None and current is not None and when <= current


def admit(db, row, cursor=None):
    # Called from start's BEGIN IMMEDIATE, before creating an item or enrollment.
    item = card(db, row["subject"], row["source_key"], row["snapshot_hash"])
    if not item:
        if cursor is not None:
            raise ValueError("defense history changed")
        return
    active, more = outstanding(
        db, row["prompt_fen"], item["id"], row["subject"], cursor=cursor, creating=row["attempt_id"]
    )
    if active or more or not due(item):
        raise ValueError("scheduled defense already open, unchecked or not due")
