"""Prepare source-bound pawn endgames for both public opening branches."""

from functools import partial

from .opening_public_fork_later import branches
from .opening_public_mate import _collect
from .opening_public_mate_coverage import finish, unavailable
from .opening_public_pawn_endgame_coverage import coverage, record
from .opening_public_pawn_endgame_game import inspect
from .opening_public_proof_coverage import _selected
from .opening_public_proof_source import MAX_GAMES
from .pawn_tables import open_verified


def branch(db, binding, move, deadline, *, start, tablebase):
    if binding["control"] == "unknown":
        return unavailable("nominal_context_unknown")
    found = _selected(db, binding, move, deadline)
    if found is None:
        return unavailable("deadline")
    rows, context = found
    selected = rows[:MAX_GAMES]
    result = coverage(context, selected, len(rows) > MAX_GAMES, binding)
    _collect(
        db,
        selected,
        binding,
        move,
        start,
        deadline,
        result,
        inspector=partial(inspect, tablebase=tablebase),
        recorder=record,
    )
    return finish(result)


def evaluate(index, identity, start, deadline):
    tablebase = open_verified()
    if tablebase is None:
        raise ValueError("pawn proof resources unavailable")
    try:
        binding = {**identity, "index_sha256": identity["policy"]["pawn_endgame"]["index_sha256"]}
        result, sample = branches(
            index, binding, deadline, brancher=partial(branch, start=start, tablebase=tablebase)
        )
        return result, sample, None
    finally:
        tablebase.close()
