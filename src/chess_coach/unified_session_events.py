"""Apply and persist subject-owned practice moves and hints exactly once."""

from .objective_pawn_contract import is_source as pawn_source
from .objective_request import enqueue
from .objective_session_dispatch import record
from .objective_session_view import display
from .related_created_view import waiting as created_waiting
from .related_discovery_contract import is_source as discovery_mate
from .unified_session_replay import previous as _previous
from .unified_session_state import session_row
from .unified_source_current import require_current


def submit(db, attempt_id, subject, *, event_id, move):
    if not isinstance(move, str):
        raise ValueError("move must be UCI text")
    return _event(db, attempt_id, subject, event_id, "move", move)


def hint(db, attempt_id, subject, *, event_id):
    return _event(db, attempt_id, subject, event_id, "hint", None)


def reveal(db, attempt_id, subject, *, event_id):
    return _event(db, attempt_id, subject, event_id, "hint", "reveal")


def show(db, attempt_id, subject, *, previous_cursor=None):
    row = session_row(db, attempt_id, subject)
    if pawn_source(row):
        return _show_pawn(db, attempt_id, subject)
    require_current(db, row)
    result = display(db, row)
    if row["source_type"] in {"corpus", "own-game", "public"}:
        from .unified_training_view import for_show

        for_show(db, row, result, previous_cursor=previous_cursor)
        # Assisted retries start another scheduled attempt from a rendered
        # receipt. Bind that form to the same reviewed source as Daily.
        from .objective_fork_contract import is_miss_source

        if is_miss_source(row) and result.get("learning", {}).get("assistance") == "assisted":
            result["retry_snapshot"] = row["snapshot_hash"]
    return result


def _show_pawn(db, attempt_id, subject):
    generation = db.connection.execute("PRAGMA data_version").fetchone()[0]
    row = session_row(db, attempt_id, subject)
    require_current(db, row)
    result = display(db, row)
    if db.connection.execute("PRAGMA data_version").fetchone()[0] != generation:
        raise ValueError("practice source changed")
    return result


def _event(db, attempt_id, subject, event_id, kind, move):
    if not isinstance(event_id, str) or not event_id or len(event_id) > 256:
        raise ValueError("event ID is required")
    if db.connection.in_transaction:
        raise RuntimeError("cannot submit during an existing transaction")
    try:
        db.connection.execute("BEGIN IMMEDIATE")
        row = session_row(db, attempt_id, subject)
        require_current(db, row)
        previous = db.connection.execute(
            """SELECT kind,submitted_move,response_json FROM unified_session_events
            WHERE attempt_id=? AND event_id=?""",
            (attempt_id, event_id),
        ).fetchone()
        result = (
            _previous(previous, kind, move, row["source_type"])
            if previous
            else _record(db, row, event_id, kind, move)
        )
        if previous is None:
            enqueue(db, row, event_id, result)
        db.connection.commit()
        from .unified_training_view import finish

        return finish(db, row, attempt_id, subject, event_id, result)
    except BaseException:
        db.connection.rollback()
        raise


def _record(db, row, event_id, kind, move):
    # Existing event retries are returned before this new-assistance guard.
    if kind == "hint" and (created_waiting(row) or discovery_mate(row)):
        raise ValueError("answer before requesting assistance")
    from . import unified_promotion_turn
    from .unified_fork_schedule import before_event

    before_event(db, row)
    unified_promotion_turn.before_event(db, row, event_id)
    return record(db, row, event_id, kind, move)
