"""Read two bounded histories. Only actual scheduler writes establish adjacency."""

from collections import defaultdict

from .mastery_time import parse_utc

LIMIT = 100
SESSIONS = """SELECT s.*, e.item_id,e.subject AS owner,e.created_at AS enrolled,
    c.attempt_id AS receipt,c.event_id,c.training_attempt_id,c.evidence_id,
    c.policy_version,c.mapper_version,c.assistance,c.outcome,c.reason,c.request_hash,
    c.response_json,c.created_at AS recorded
    FROM unified_sessions s INDEXED BY idx_unified_sessions_subject
    LEFT JOIN unified_training_enrollments e ON e.attempt_id=s.attempt_id
    LEFT JOIN unified_training_completions c ON c.attempt_id=s.attempt_id
    WHERE s.subject=? ORDER BY s.started_at DESC,s.attempt_id LIMIT ?"""
ATTEMPTS = """SELECT id,item_id,rating,reviewed_at,scheduler_version,scheduler_config_json
    FROM training_attempts NOT INDEXED ORDER BY id DESC LIMIT ?"""


def timestamp(raw):
    when = parse_utc(raw)
    if when is None or when.isoformat() != raw:
        raise ValueError("invalid review clock")
    return when


def windows(db, subject):
    sessions = db.connection.execute(SESSIONS, (subject, LIMIT + 1)).fetchall()
    attempts = db.connection.execute(ATTEMPTS, (LIMIT + 1,)).fetchall()
    return sessions[:LIMIT], attempts, len(sessions) > LIMIT, len(attempts) > LIMIT


def _order(group, boundary):
    # Scheduler writes reject backwards time. A tie makes both endpoints
    # ambiguous, including for the next review which needs one predecessor.
    last = None
    ambiguous = set()
    for row in group:
        when = timestamp(row["reviewed_at"])
        # At cutoff an unseen same-item tie may precede the oldest
        # in-window write. Only an earlier write inside the window can
        # rule that out, even if the sentinel belongs to this item.
        if boundary is not None and (last is None or last[0] == boundary):
            ambiguous.add(row["id"])
        if last is not None:
            previous, earlier = last
            if earlier > when:
                raise ValueError("inconsistent review order")
            if earlier == when:
                ambiguous.update((previous, row["id"]))
        last = row["id"], when
    return ambiguous


def history(rows):
    # The sentinel can disprove chronology or uniqueness at the boundary.
    # Never admit it as a receipt or use it to establish a predecessor.
    boundary = rows[LIMIT]["id"] if len(rows) > LIMIT else None
    groups = defaultdict(list)
    for row in reversed(rows):
        groups[row["item_id"]].append(row)
    attempts, previous = {}, {}
    for group in groups.values():
        try:
            ambiguous = _order(group, boundary)
        except ValueError:
            continue
        prior = None
        for row in group:
            key = row["id"]
            if key not in ambiguous:
                attempts[key] = row
                previous[key] = prior
            # Even an unlinked, ambiguous or incompatible review breaks the chain.
            prior = key
    return attempts, previous
