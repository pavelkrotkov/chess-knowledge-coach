"""Reconstruct the exact execution card's review generation inside a single snapshot."""

from time import monotonic

from .tactical_course_budget import SLICE_SECONDS
from .unified_fork_attempt import classify
from .unified_fork_imports import competing
from .unified_fork_receipt import timestamp

# Neither table has an item index. Bound the input before filtering as well as
# the number of proofs. A partial history can never establish exclusivity.
MAX_ROWS = 65536
MAX_ATTEMPTS = 256


def _bounded_history(db, card, grading):
    full = False
    for table in ("unified_training_enrollments", "training_attempts"):
        count = db.connection.execute(
            f"SELECT COUNT(*) FROM (SELECT 1 FROM {table} LIMIT ?)", (MAX_ROWS + 1,)
        ).fetchone()[0]
        if count > MAX_ROWS:
            raise ValueError("incomplete fork history")
        if count == MAX_ROWS:
            # Recovery adds only an unassisted grade, never an enrollment.
            if grading and table == "training_attempts":
                raise ValueError("fork grade history full")
            full = True
    rows = db.connection.execute(
        "SELECT * FROM unified_training_enrollments WHERE item_id=? LIMIT ?",
        (card["id"], MAX_ATTEMPTS + 1),
    ).fetchall()
    if len(rows) > MAX_ATTEMPTS:
        raise ValueError("too many fork attempts")
    return rows, full or len(rows) == MAX_ATTEMPTS


def _generation(db, card, grades):
    # Every graded receipt validates its unique training_attempt_id, including
    # the item and review time. Equal counts then rule out unlinked reviews.
    count = db.connection.execute(
        "SELECT COUNT(*) FROM training_attempts WHERE item_id=?", (card["id"],)
    ).fetchone()[0]
    if count != len(grades):
        raise ValueError("unlinked fork review")
    previous = None
    for grade in sorted(grades, key=lambda entry: entry.started):
        if previous:
            _after(previous, grade.started)
        previous = grade
    if previous is None:
        if card["last_review"] is not None:
            raise ValueError("missing fork review")
    elif (timestamp(card["last_review"]), timestamp(card["due"])) != (
        previous.reviewed,
        previous.due,
    ):
        raise ValueError("fork schedule changed")
    return previous


def _after(previous, started):
    # Clock equality suffices for due, never for settlement. IDs have no
    # chronological meaning, even when two events share a timestamp.
    if started <= previous.saved or started < previous.due:
        raise ValueError("overlapping fork grades")


class ScheduledElsewhere(ValueError):
    """A new source cannot take ownership of another import's schedule."""


def check_imports(db, reference, until=None, *, enrolled=False):
    if until is None:
        until = monotonic() + SLICE_SECONDS

    def check():
        if monotonic() >= until:
            raise TimeoutError

    duplicate = competing(db, reference, MAX_ROWS, check)
    check()
    if duplicate:
        # Two durable cards need reconciliation. A provisional second
        # item just rolls back, leaving the ordinary Daily path intact.
        if enrolled:
            raise ValueError("overlapping import schedules")
        raise ScheduledElsewhere("Already scheduled from another import. Check the Daily plan.")


def history(db, card, *, creating=False, grading=False):
    until = monotonic() + SLICE_SECONDS
    rows, full = _bounded_history(db, card, grading)
    check_imports(db, card["source_ref"], until, enrolled=bool(rows))
    grades, active = _collect(db, rows, until)
    # A fresh ID can resolve to the sole active attempt without inserting.
    if full and creating and not active:
        raise ValueError("fork history full")
    previous = _generation(db, card, grades)
    if previous and active:
        _after(previous, timestamp(active[0]["started_at"]))
    if monotonic() >= until:
        raise TimeoutError
    return active, previous


def _collect(db, rows, until):
    grades = []
    active = None
    for enrollment in rows:
        if monotonic() >= until:
            raise TimeoutError
        grade, pending = classify(db, enrollment)
        if grade:
            grades.append(grade)
        if pending:
            if active:
                raise ValueError("multiple unsettled fork attempts")
            active = pending
    return grades, active
