"""Seek the newest enrollment or prior grade without scanning rehearsal history."""

import hmac

from .curriculum_cursor_signature import sign
from .fact_fingerprint import canonical
from .learner_identity import normalize_identity
from .recurrence_snapshot import read_snapshot

PAGE = 256


def _prompt(db, fen, item, owner, before, creating):
    # Fast path when other positions have crowded out the enrollment page.
    return db.connection.execute(
        """WITH recent AS MATERIALIZED (
          SELECT rowid AS seq,attempt_id FROM unified_sessions
          INDEXED BY idx_recognition_unified_prompt
          WHERE prompt_fen=? AND rowid < COALESCE(
            (SELECT rowid FROM unified_sessions WHERE attempt_id=?),9223372036854775807)
          ORDER BY rowid DESC LIMIT ?)
        SELECT s.attempt_id FROM recent s
        CROSS JOIN unified_training_enrollments e ON e.attempt_id=s.attempt_id
        LEFT JOIN unified_training_completions c ON c.attempt_id=s.attempt_id
        WHERE e.item_id=? AND e.subject=? AND (? IS NULL OR c.training_attempt_id IS NOT NULL)
        ORDER BY s.seq DESC LIMIT 1""",
        (fen, before or creating, PAGE, item, owner, before),
    ).fetchone()


def _anchor(db, before):
    if before is not None:
        return db.connection.execute(
            "SELECT rowid,attempt_id FROM unified_training_enrollments WHERE attempt_id=?",
            (before,),
        ).fetchone()
    return db.connection.execute(
        "SELECT rowid,attempt_id FROM unified_training_enrollments WHERE rowid>0 ORDER BY rowid DESC LIMIT 1"
    ).fetchone()


def _token(db, scope, page):
    payload = canonical(["defense-history-v1", scope, PAGE, page]).encode()
    return f"{page}.{sign(db, payload).hex()}"


def _page(db, scope, cursor):
    if cursor is None:
        return 0
    if not isinstance(cursor, str) or len(cursor) > 90 or not cursor.isascii():
        raise ValueError("invalid defense cursor")
    page = int(cursor.partition(".")[0])
    if page < 1 or not hmac.compare_digest(cursor, _token(db, scope, page)):
        raise ValueError("defense history changed; restart the check")
    return page


def _enrolled(db, upper, item, owner, graded):
    # Enrollment is append-only. Bound the integer primary key range *before*
    # filtering by item, even when every intervening row belongs to another card.
    return db.connection.execute(
        """SELECT e.attempt_id FROM unified_training_enrollments e
        LEFT JOIN unified_training_completions c ON c.attempt_id=e.attempt_id
        WHERE e.rowid BETWEEN ? AND ? AND e.item_id=? AND e.subject=?
        AND (?=0 OR c.training_attempt_id IS NOT NULL)
        ORDER BY e.rowid DESC LIMIT 1""",
        (upper - PAGE + 1, upper, item, owner, graded),
    ).fetchone()


def find(db, fen, item, subject, *, before=None, cursor=None, creating=None):
    # Signing the current head makes a skipped prefix safe to reuse. Admission
    # verifies it again after BEGIN IMMEDIATE, before adding the new enrollment.
    with read_snapshot(db):
        head = _anchor(db, before)
        if not head:
            raise ValueError("missing defense history")
        owner = normalize_identity(subject)
        scope = [owner, item, before, list(head)]
        page = _page(db, scope, cursor)
        upper = head[0] - (before is not None) - page * PAGE
        match = _enrolled(db, upper, item, owner, before is not None)
        if not match and not page:
            match = _prompt(db, fen, item, owner, before, creating)
        if match:
            return match[0], None
        return None, _token(db, scope, page + 1) if upper > PAGE else None
