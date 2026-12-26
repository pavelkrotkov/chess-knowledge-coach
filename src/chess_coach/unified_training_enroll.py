"""Bind newly created qualified attempts to an owner-specific review item."""

from . import unified_defense_schedule as defense
from . import unified_promotion_schedule as promotion
from .learner_identity import normalize_identity
from .unified_session_state import now
from .unified_training_enroll_policy import policy
from .unified_training_item import existing, training_item
from .unified_training_owned_fork import SOURCE as FORK_SOURCE
from .unified_training_owned_fork import is_source as fork_source


def enroll(db, row, *, training, item_id, created, goal, defense_cursor=None):
    if db.compat32:
        raise ValueError("new qualified mate training is unavailable")
    if existing(db, row, training, item_id):
        if fork_source(row):
            from .unified_fork_schedule import reopen

            return reopen(db, row)
        return promotion.reopen(db, row)
    source, skill = policy(row, goal, training, created)
    subject = normalize_identity(row["subject"])
    if subject is None:
        raise ValueError("training requires a learner identity")
    item_id = _item(db, row, item_id, source, skill, defense_cursor)
    resumed = _resume(db, row, item_id, source)
    if resumed is not None:
        return resumed
    db.connection.execute(
        "INSERT INTO unified_training_enrollments VALUES(?,?,?,?)",
        (row["attempt_id"], item_id, subject, now()),
    )


def _resume(db, row, item_id, source):
    # Both explicit reviews and new offers resolve to the same item.
    # Resume before writing another immutable enrollment.
    if source == FORK_SOURCE:
        from .unified_fork_schedule import admit

        return admit(db, row, item_id, created=True)
    if source in promotion.SOURCES:
        return promotion.admit(db, row, item_id)
    return None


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
        return enroll(
            db,
            row,
            training=training,
            item_id=item_id,
            created=created,
            goal=goal,
            defense_cursor=defense_cursor,
        )
