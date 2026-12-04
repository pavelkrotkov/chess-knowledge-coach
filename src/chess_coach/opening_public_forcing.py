"""Prepare bounded public forcing-response matrices on both branches."""

from functools import partial

from .opening_public_forcing_coverage import collect
from .opening_public_fork_later import branches
from .opening_public_mate_coverage import coverage, finish, unavailable
from .opening_public_proof_coverage import _selected
from .opening_public_proof_source import MAX_GAMES


def branch(db, binding, move, deadline, *, start):
    if binding["control"] == "unknown":
        return unavailable("nominal_context_unknown")
    found = _selected(db, binding, move, deadline)
    if found is None:
        return unavailable("deadline")
    rows, context = found
    selected = rows[:MAX_GAMES]
    result = coverage(context, selected, len(rows) > MAX_GAMES, binding, kind="forcing_response")
    result.update(
        categories={},
        contexts={},
        single=None,
        positions_examined=0,
        positions_unvisited=0,
        unfinished_games=0,
    )
    collect(db, selected, binding, move, start, deadline, result)
    result["applicable"] = result["supported"]
    result["applicability_unknown"] = len(selected) - result["supported"]
    return finish(result)


def evaluate(index, identity, start, deadline):
    binding = {**identity, "index_sha256": identity["policy"]["forcing_response"]["index_sha256"]}
    result, sample = branches(index, binding, deadline, brancher=partial(branch, start=start))
    return result, sample, None
