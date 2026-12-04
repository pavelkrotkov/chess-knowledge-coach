"""Read only a current, immutable public opening proof preparation."""

import sqlite3

from .opening_public_capture_pv_current import verify as verify_capture_pv
from .opening_public_capture_pv_policy import policy as capture_pv_policy
from .opening_public_defense_pv_policy import policy as defense_policy
from .opening_public_proof_current import confirm
from .opening_public_proof_read_selection import qualified, select
from .opening_public_proof_source import binding, check
from .opening_public_proof_view import requested, view
from .style_schedule_budget import BudgetExceeded, history_budget
from .tactical_study_path import planning


def lookup(
    db,
    root,
    subject,
    game_id,
    position_id,
    alternative,
    deadline,
    *,
    fork_window="initial",
    proof_kind="fork",
):
    try:
        directory, _ = planning(root, subject)
        version = db.connection.execute("PRAGMA data_version").fetchone()[0]
        with history_budget(deadline=deadline):
            identity, index = binding(
                db, root, subject, game_id, position_id, alternative, deadline
            )
        value, legacy, full = select(
            directory, identity, root, subject, deadline, fork_window, proof_kind
        )
        check(deadline)
        if proof_kind == "pawn_endgame":
            from .pawn_tables import verified_manifest

            if verified_manifest() is None:
                return None
        if value is None:
            return None
        if not qualified(proof_kind, value, full):
            return None
        pv_policies = {"defense_pv": defense_policy, "capture_pv": capture_pv_policy}
        if proof_kind in pv_policies:
            verify_capture_pv(index, pv_policies[proof_kind](identity), value["branches"], deadline)
        confirm(
            db,
            root,
            subject,
            game_id,
            position_id,
            alternative,
            deadline,
            identity,
            index,
            full,
            version,
        )
        return requested(view(value, legacy), fork_window, proof_kind)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, TimeoutError, BudgetExceeded):
        return None
