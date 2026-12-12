"""Invalidate mastery for changed validation or a changed defense snapshot."""

from sqlite3 import Row

from .db import Database
from .fork_defense_contract import MAPPER
from .objective_fork_defense_contract import VERSION

LOOKUP_WINDOW = 256
SUPPORT_LIMIT = 4096


def invalidate_changed_eligibility(db: Database, row: Row, decision: str) -> None:
    if row["mapping_run_id"] is not None and row["run_status"] != "active":
        return
    changed = (row["human_validated"] == 1) != (decision == "accept")
    if not changed and not uses_defense(db, row):
        return
    db.connection.execute(
        "UPDATE mastery_states SET is_stale = 1 WHERE subject = ? AND skill = ? AND operation = ?",
        (row["subject"], row["skill"], row["operation"]),
    )


def uses_defense(db: Database, row: Row) -> bool:
    """Check current training support while the game mapping is still active."""
    # A second acceptance changes the snapshot too. Rejected or revoked
    # sources cannot supply it.
    if db.compat32 or row["mapping_producer"] != MAPPER:
        return False
    from .evidence_review_state import review_identity
    from .related_fork_prevention_policy import identity_matches

    if not identity_matches(db, review_identity(row), row["subject"]):
        return False
    state = db.connection.execute(
        """SELECT id FROM mastery_states WHERE subject=? AND skill='fork'
        AND operation='prevent' AND is_stale=0""",
        (row["subject"],),
    ).fetchone()
    if not state:
        return False
    # No state_id index. Bound the event search by primary key and follow
    # only the evidence that survived deduplication in the latest estimate.
    event = db.connection.execute(
        """SELECT id FROM mastery_events
        WHERE id > (SELECT max(id) FROM mastery_events) - ? AND state_id=?
        ORDER BY id DESC LIMIT 1""",
        (LOOKUP_WINDOW, state["id"]),
    ).fetchone()
    if event:
        # Check size before materializing a potentially long evidence list.
        with db.connection.blobopen(
            "mastery_events", "evidence_ids_json", event[0], readonly=True
        ) as ids:
            if len(ids) <= SUPPORT_LIMIT:
                return _includes_source(db, ids.read().decode(), row["id"])
    return _has_grade(db, row)


def _includes_source(db: Database, ids: str, source: int) -> bool:
    match = db.connection.execute(
        """SELECT 1 FROM json_each(?) ids
        CROSS JOIN unified_training_completions c ON c.evidence_id=ids.value
        CROSS JOIN unified_sessions s ON s.attempt_id=c.attempt_id
        WHERE s.source_type='own-game' AND s.source_version=? AND s.source_key=? LIMIT 1""",
        (ids, VERSION, str(source)),
    ).fetchone()
    return match is not None


def _has_grade(db: Database, row: Row) -> bool:
    # Outside the event budget, conservatively check for grades on this owner's
    # exact source. The indexed range spans all SHA-256 snapshots for that key.
    from .unified_defense_schedule import SOURCE
    from .unified_training_item import source_ref

    key = row["subject"], VERSION, str(row["id"])
    cards = db.connection.execute(
        """SELECT last_review IS NOT NULL FROM training_items
        WHERE source_type=? AND source_ref BETWEEN ? AND ?
        ORDER BY source_ref LIMIT ?""",
        (SOURCE, source_ref(*key, "0" * 64), source_ref(*key, "f" * 64), LOOKUP_WINDOW + 1),
    ).fetchall()
    return len(cards) > LOOKUP_WINDOW or any(card[0] for card in cards)
