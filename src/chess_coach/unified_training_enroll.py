"""Bind newly created qualified attempts to an owner-specific review item."""

from . import unified_defense_schedule as defense
from .learner_identity import normalize_identity
from .unified_session_state import now
from .unified_training_enroll_policy import policy
from .unified_training_item import existing, training_item


def enroll(db, row, *, training, item_id, created, goal, defense_cursor=None):
    if db.compat32:
        raise ValueError("new qualified mate training is unavailable")
    if existing(db, row, training, item_id):
        return
    source, skill = policy(row, goal, training, created)
    from .unified_training_canonical_promotion import FORCED_SOURCE, SOURCE

    if source in {SOURCE, FORCED_SOURCE}:
        from .plan_promotion_catalog import collection

        collection(db)
    subject = normalize_identity(row["subject"])
    if subject is None:
        raise ValueError("training requires a learner identity")
    item_id = _item(db, row, item_id, source, skill, defense_cursor)
    db.connection.execute(
        "INSERT INTO unified_training_enrollments VALUES(?,?,?,?)",
        (row["attempt_id"], item_id, subject, now()),
    )


def _item(db, row, item_id, source, skill, defense_cursor):
    if source == defense.SOURCE:
        defense.admit(db, row, defense_cursor)
        return training_item(db, row, item_id, source=source, skill=skill, operation="prevent")
    if source:
        return training_item(db, row, item_id, source=source, skill=skill)
    return training_item(db, row, item_id)


def enroll_if_requested(
    db, row, *, training, item_id, created, goal, expected_snapshot=None, defense_cursor=None
):
    if expected_snapshot is not None and row["snapshot_hash"] != expected_snapshot:
        raise ValueError("practice source changed")
    if training or item_id is not None:
        enroll(
            db,
            row,
            training=training,
            item_id=item_id,
            created=created,
            goal=goal,
            defense_cursor=defense_cursor,
        )
