"""Prepare a bounded shelter comparison for both original public branches."""

from .opening_public_fork_later import branches
from .opening_public_mate_coverage import coverage, finish, unavailable
from .opening_public_proof_coverage import _selected
from .opening_public_proof_source import MAX_GAMES
from .opening_public_shelter_collect import COUNTS, collect


def branch(db, binding, move, deadline):
    if binding["control"] == "unknown":
        return unavailable("nominal_context_unknown")
    found = _selected(db, binding, move, deadline)
    if found is None:
        return unavailable("deadline")
    rows, context = found
    selected = rows[:MAX_GAMES]
    result = coverage(context, selected, len(rows) > MAX_GAMES, binding, kind="king_shelter")
    result.update(dict.fromkeys(COUNTS, 0))
    collect(db, selected, binding, move, deadline, result)
    return finish(result)


def evaluate(index, identity, start, deadline):
    binding = {**identity, "index_sha256": identity["policy"]["king_shelter"]["index_sha256"]}
    result, sample = branches(index, binding, deadline, brancher=branch)
    return result, sample, None
