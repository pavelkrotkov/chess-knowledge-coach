"""Keyset-page due puzzle tasks before new material."""

from datetime import datetime

from .curriculum_due_fetch import fetch as _fetch
from .curriculum_unified_reference import candidate as source_candidate
from .db import Database
from .mastery_time import parse_utc


def due_page(db: Database, now: datetime, after: list | None, limit: int):
    count = limit + 1
    if after is None:
        return _fetch(db, now, "", [], count)
    rows = _fetch(db, now, " AND julianday(due)=? AND id>?", after, count, order="id")
    if len(rows) < count:
        rows.extend(_fetch(db, now, " AND julianday(due)>?", [after[0]], count - len(rows)))
    return rows


def due_candidate(db: Database, row, now: datetime, subject_hash: str, *, scan=None) -> dict | None:
    due = parse_utc(row["due"])
    if due is None or due > now:
        return None
    _, candidate = source_candidate(db, row, subject_hash)
    if candidate is None:
        return None
    if "defense_check" in candidate:
        if scan is not None:
            scan.setdefault("defense_checks", []).append(candidate["defense_check"])
        return None
    # Keep the card in prompt deduplication even while it cannot start.
    # Filtering at the source lookup would also hide it from new-item checks.
    if _fork_held(db, row, now, scan):
        return None
    return {**candidate, "kind": "due", "item_id": row["id"], "due": due.isoformat()}


def _fork_held(db, row, now, scan):
    from .unified_fork_schedule import ForkUnavailable, inspect_card
    from .unified_training_owned_fork import SOURCE

    if row["source_type"] != SOURCE:
        return False
    try:
        active = inspect_card(db, row["id"], as_of=now)
        if not active:
            return False
        if scan is not None:
            session, action, _ = active
            scan.setdefault("fork_checks", []).append(
                (session["subject"], session["attempt_id"], action)
            )
        return True
    except ForkUnavailable as error:
        message = str(error)
    if scan is not None:
        scan["fork_notice"] = message
    return True
