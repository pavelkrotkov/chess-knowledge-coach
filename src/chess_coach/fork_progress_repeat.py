"""Select one pair of consecutive grades without scanning a card's full history."""

from .fork_progress_window import LIMIT
from .fork_repeat_grade import grade, source
from .fork_repeat_identity import bounded_game
from .fork_repeat_source import shared_source
from .objective_fork_contract import is_miss_source
from .recurrence_snapshot import read_snapshot
from .unified_session_state import session_row


def _pair(db, subject):
    # Limit owner sessions before filtering by exercise or receipt. The extra
    # row detects a boundary that could split simultaneous starts.
    rows = db.connection.execute(
        """SELECT s.attempt_id, s.started_at, s.source_type, s.source_version, s.objective,
                  e.item_id, c.training_attempt_id
           FROM unified_sessions s INDEXED BY idx_unified_sessions_subject
           LEFT JOIN unified_training_enrollments e USING(attempt_id)
           LEFT JOIN unified_training_completions c USING(attempt_id)
           WHERE s.subject=? ORDER BY s.started_at DESC,s.attempt_id LIMIT ?""",
        (subject, LIMIT + 1),
    ).fetchall()
    if len(rows) > LIMIT and rows[LIMIT - 1]["started_at"] == rows[LIMIT]["started_at"]:
        return None
    return _latest_grades(rows[:LIMIT])


def _latest_grades(rows):
    graded = [row for row in rows if row["training_attempt_id"] is not None and is_miss_source(row)]
    # Start order still chooses the first repeated item. Its grades can
    # settle in any order, including after a third session has started.
    seen = set()
    for row in graded:
        item = row["item_id"]
        if item in seen:
            same = (grade for grade in graded if grade["item_id"] == item)
            return sorted(same, key=lambda grade: grade["training_attempt_id"])[-2:]
        seen.add(item)
    return None


def _consecutive(db, first, second):
    low, high = first["training_attempt_id"], second["training_attempt_id"]
    if not 0 < low < high or high - low > LIMIT + 1:
        return False
    # A review outside unified practice still interrupts the sequence. Never
    # filter by item until the entire bounded primary-key interval is known.
    rows = db.connection.execute(
        "SELECT item_id FROM training_attempts WHERE id>? AND id<? ORDER BY id LIMIT ?",
        (low, high, LIMIT + 1),
    ).fetchall()
    return len(rows) == high - low - 1 and all(row[0] != first["item_id"] for row in rows)


def example(db, subject, cutoff, check):
    if db.compat32:
        return None
    with read_snapshot(db):
        pair = _pair(db, subject)
        if not pair or not _consecutive(db, *pair):
            return None
        return _verified_pair(db, subject, pair, cutoff, check)


def _verified_pair(db, subject, pair, cutoff, check):
    a, b = [session_row(db, row["attempt_id"], subject) for row in pair]
    keys = ("source_type", "source_version", "source_key", "snapshot_hash")
    if any(a[key] != b[key] for key in keys):
        return None
    origin = source(db, a)
    if origin != source(db, b):
        return None
    bounded_game(db, origin["game_id"])
    check()
    with shared_source(db, a, origin["game_id"]):
        first = grade(db, a, cutoff)
        check()
        second = grade(db, b, cutoff)
    if first["prompt"] != second["prompt"]:
        return None
    ordered = first["settled"] < second["start"]
    return {
        "source": origin,
        "grades": (first, second),
        "successes": int(first["success"]) + int(second["success"]),
        "ordered": ordered,
        "due": ordered and first["due"] <= second["start"],
    }
