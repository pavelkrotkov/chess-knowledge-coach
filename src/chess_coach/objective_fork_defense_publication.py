"""Recheck fork-defense results and publish enrolled learning with new verdicts."""

import sqlite3
from contextlib import suppress

from .objective_current import current
from .objective_fork_avoidance_contract import OBJECTIVE as AVOIDANCE_OBJECTIVE
from .objective_fork_defense_budget import BudgetExceeded
from .objective_fork_defense_contract import OBJECTIVE
from .objective_verify import unresolved


def current_existing(db, request, result):
    if request["objective_version"] not in {OBJECTIVE, AVOIDANCE_OBJECTIVE}:
        return result
    try:
        current(db, request)
    except BudgetExceeded:
        return unresolved(request, "fork_proof_budget_exhausted")
    except (ValueError, KeyError, TypeError, IndexError):
        return unresolved(request, "source_unavailable")
    return result


def finish(db, request, result, checked):
    """Use the publication recheck under the same write lock and proof budget."""
    if db.compat32 or request["objective_version"] != OBJECTIVE or result["status"] != "correct":
        return

    from . import unified_defense_learning as policy
    from .training_transaction import training_transaction
    from .unified_capture_completion import _save

    # A failed learning savepoint must leave the verdict and explicit retry intact.
    with suppress(ValueError, sqlite3.Error, RuntimeError, OverflowError), training_transaction(db):
        row, events = checked
        proof = policy.checked_proof(db, request, row, events)
        _save(db, row, *proof, policy)
