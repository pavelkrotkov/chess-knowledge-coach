"""Own one bounded opening census and its shared evidence account."""

import sqlite3
from typing import Any, cast

from .opening_branch_targets_owned import Account
from .opening_context_history import sample
from .opening_integrated_database import _identity as database_identity
from .opening_preparation_history import selection
from .style_schedule_budget import LIMIT as HISTORY_LIMIT
from .tactical_course_budget import PreviewUnavailable


def create(db, root, subject, budget, binding, checksum):
    held = database(db)
    census = sample(db, subject, budget, include_occurrences=True)
    occurrences = census[-1]
    game_ids = {item.game_id for group in occurrences.values() for item in group}
    try:
        with budget.scope(snapshot=False):
            selected = selection(db, subject)
    except (sqlite3.Error, ValueError, TimeoutError, PreviewUnavailable):
        budget.check()
        selected = None
    return {
        "root": root,
        "subject": subject,
        "checksum": checksum,
        "budget": budget,
        "binding": binding,
        "database": held,
        "census": census,
        "occurrences": occurrences,
        "account": Account(db, subject, game_ids, budget) if game_ids else None,
        "preparation_selection": selected,
        "anchor_source_work": {"used": 0, "limit": HISTORY_LIMIT},
        "confirmations": [],
        "finite_checks": [],
    }


def reuse(db, root, subject, budget, binding, checksum, request_state, preference):
    shared: dict[str, Any] | None = getattr(budget, "_context816", None)
    if shared is None:
        shared = create(db, root, subject, budget, binding, checksum)
    else:
        if (shared["root"], shared["subject"], shared["binding"], shared["checksum"]) != (
            root,
            subject,
            binding,
            checksum,
        ):
            raise ValueError("opening request source changed")
        budget.check()
    if request_state is not None and request_state is not shared:
        request_state.update(shared)
        shared = request_state
    shared["preference"] = preference
    cast(Any, budget)._context816 = shared
    return shared


def database(db):
    return database_identity(db.path)[:3], db.connection.execute("PRAGMA data_version").fetchone()[
        0
    ]
