"""Page the owner's sessions before filtering to enrolled unfinished defenses."""

from .learner_identity import normalize_identity
from .objective_fork_defense_contract import VERSION
from .unified_defense_schedule import SOURCE, unfinished
from .unified_session_state import session_row
from .unified_source_current import require_current

PAGE = 32


def _rows(db, subject, after):
    # The index mixes DESC and ASC. Split ties into two seeks so a frozen
    # clock does not force SQLite to revisit the entire subject prefix.
    query = """SELECT attempt_id,source_version FROM unified_sessions
        INDEXED BY idx_unified_sessions_subject WHERE subject=? """
    tail = " ORDER BY started_at DESC,attempt_id LIMIT ?"
    if after is None:
        return db.connection.execute(query + tail, (subject, PAGE + 1)).fetchall()
    marker = db.connection.execute(
        "SELECT started_at FROM unified_sessions WHERE subject=? AND attempt_id=?",
        (subject, after),
    ).fetchone()
    if not marker:
        raise ValueError("unknown resume cursor")
    rows = db.connection.execute(
        query + "AND started_at=? AND attempt_id>?" + tail, (subject, marker[0], after, PAGE + 1)
    ).fetchall()
    rows.extend(
        db.connection.execute(
            query + "AND started_at<?" + tail, (subject, marker[0], PAGE + 1 - len(rows))
        ).fetchall()
    )
    return rows


def _enrolled(db, subject, row):
    if row["source_version"] != VERSION:
        return False
    return db.connection.execute(
        """SELECT 1 FROM unified_training_enrollments e JOIN training_items i ON i.id=e.item_id
        WHERE e.attempt_id=? AND e.subject=? AND i.source_type=?
        AND i.skill='fork' AND i.operation='prevent'""",
        (row["attempt_id"], normalize_identity(subject), SOURCE),
    ).fetchone()


def _current(db, subject, attempt):
    try:
        require_current(db, session_row(db, attempt, subject))
    except ValueError:
        return False
    return True


def visible_recent(db, subject, row):
    if db.compat32 or not _enrolled(db, subject, row):
        return True
    return _current(db, subject, row["attempt_id"])


def resume(db, subject, after):
    rows = _rows(db, subject, after)
    attempts = []
    for row in rows[:PAGE]:
        if _enrolled(db, subject, row):
            active = unfinished(db, row["attempt_id"])
            if active and _current(db, subject, row["attempt_id"]):
                attempts.append(active)
    return attempts, rows[PAGE - 1]["attempt_id"] if len(rows) > PAGE else None
