"""Page the owner's sessions before filtering to enrolled unfinished defenses."""

from .decision_run_batch import check_runs
from .learner_identity import normalize_identity
from .objective_fork_defense_contract import is_source
from .recurrence_snapshot import read_snapshot
from .unified_defense_schedule import SOURCE, unfinished
from .unified_session_state import session_row
from .unified_source_current import require_current

PAGE = 32


def _rows(db, subject, after):
    # The index mixes DESC and ASC. Split ties into two seeks so a frozen
    # clock does not force SQLite to revisit the entire subject prefix.
    query = """SELECT attempt_id,source_type,source_version,objective,source_key FROM unified_sessions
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
    if not is_source(row):
        return False
    return db.connection.execute(
        """SELECT 1 FROM unified_training_enrollments e JOIN training_items i ON i.id=e.item_id
        WHERE e.attempt_id=? AND e.subject=? AND i.source_type=?
        AND i.skill='fork' AND i.operation='prevent'""",
        (row["attempt_id"], normalize_identity(subject), SOURCE),
    ).fetchone()


def _candidates(db, subject, rows):
    keys = {row["source_key"] for row in rows if is_source(row)}
    return {
        run[0]
        for key in keys
        for run in db.connection.execute(
            """SELECT s.output_id FROM evidence_mappings e
            JOIN positions p ON p.id=e.position_id
            JOIN pipeline_stages s ON s.game_id=p.game_id AND s.stage='analysis'
            WHERE e.id=? AND e.subject=? AND s.status='complete' AND s.output_id IS NOT NULL""",
            (key, normalize_identity(subject)),
        )
    }


def visible(db, subject, rows):
    # Callers select and filter the raw page under one read snapshot.
    hashes = {}
    result = []
    with check_runs(db, _candidates(db, subject, rows)):
        for row in rows:
            if is_source(row):
                try:
                    session = session_row(db, row["attempt_id"], subject)
                    require_current(db, session, _defense_hashes=hashes)
                except ValueError:
                    continue
            result.append(row)
    return result


def resume(db, subject, after):
    with read_snapshot(db):
        rows = _rows(db, subject, after)
        pending = []
        for row in rows[:PAGE]:
            if _enrolled(db, subject, row):
                attempt = unfinished(db, row["attempt_id"])
                if attempt:
                    pending.append({**row, "active": attempt})
        attempts = [row["active"] for row in visible(db, subject, pending)]
        return attempts, rows[PAGE - 1]["attempt_id"] if len(rows) > PAGE else None
