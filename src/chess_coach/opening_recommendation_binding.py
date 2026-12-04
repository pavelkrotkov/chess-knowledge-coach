"""Recheck queue and public bindings under bounded request-local history."""

from .opening_public_proof_source import _selected_binding
from .opening_public_proof_source import binding as proof_binding
from .opening_queue_binding import snapshot
from .opening_queue_location import location
from .recurrence_snapshot import read_snapshot
from .style_schedule_budget import history_budget


def _stamp(db, root, learner):
    return (
        db.connection.execute("PRAGMA data_version").fetchone()[0],
        db.connection.total_changes,
        location(db, root, learner)[1],
    )


def _separate(db, root, learner, decision, database, move, budget):
    with history_budget(deadline=budget.expires):
        _, source, config, _ = snapshot(
            db,
            database,
            learner,
            decision["game_id"],
            decision["position_id"],
            move,
            deadline=budget.expires,
            budget=budget,
        )
    with history_budget(deadline=budget.expires), budget.scope(snapshot=False):
        base, _ = proof_binding(
            db, root, learner, decision["game_id"], decision["position_id"], move, budget.expires
        )
    if base["source"] != source:
        raise ValueError("opening binding changed")
    return source, config, base


def bindings(db, root, learner, decision, database, move, budget):
    if db.connection.in_transaction:
        return _separate(db, root, learner, decision, database, move, budget)
    budget.check()
    before = _stamp(db, root, learner)
    if before[2] != database:
        raise ValueError("opening database changed")
    with read_snapshot(db):
        with history_budget(deadline=budget.expires):
            _, source, config, owned = snapshot(
                db,
                database,
                learner,
                decision["game_id"],
                decision["position_id"],
                move,
                deadline=budget.expires,
                budget=budget,
            )
        with budget.scope(snapshot=False):
            base, _ = _selected_binding(
                db, root, learner, decision["game_id"], budget.expires, database, source, owned
            )
    if _stamp(db, root, learner) != before or base["source"] != source:
        raise ValueError("opening binding changed")
    budget.check()
    return source, config, base
