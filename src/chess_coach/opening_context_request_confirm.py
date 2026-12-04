"""Recheck bounded opening request sources before returning a result."""

import time

from .opening_context_request_watch import _confirm_snapshot as _confirm_snapshot
from .opening_context_request_watch import _confirm_sources as _confirm_sources
from .opening_context_request_watch import _source_snapshot as _source_snapshot
from .opening_integrated_database import _identity as database_identity
from .opening_unfamiliar_guard import check
from .style_projection_read import read as projection_read


def confirm(db, root, subject, state, identity, generation):
    if [
        *database_identity(db.path)[:3],
        db.connection.execute("PRAGMA data_version").fetchone()[0],
    ] != [*identity, generation]:
        raise ValueError("opening database changed")
    if state.get("finite_unavailable"):
        budget = state["budget"]
        for callback in state["confirmations"]:
            callback()
        if "projection" in state:
            current = projection_read(
                root, subject, database=db.path, deadline=min(budget.expires, time.monotonic() + 12)
            )
            if current != state["projection"]:
                raise ValueError("owned style projection changed")
    finite(db, root, subject, state, require_available=False)


def finite(db, root, subject, state, *, require_available=True):
    budget = state["budget"]
    budget.check()
    if require_available and state.get("finite_unavailable"):
        raise ValueError("opening captured source unavailable")
    check(db, root, subject, state["binding"], budget)
    if (
        database_identity(db.path)[:3],
        db.connection.execute("PRAGMA data_version").fetchone()[0],
    ) != state["database"]:
        raise ValueError("opening database changed")
    for callback in state["finite_checks"]:
        callback()
    check(db, root, subject, state["binding"], budget)
    if (
        database_identity(db.path)[:3],
        db.connection.execute("PRAGMA data_version").fetchone()[0],
    ) != state["database"]:
        raise ValueError("opening database changed")
    budget.check()
