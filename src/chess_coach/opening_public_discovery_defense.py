"""Prepare one bound discovery-defense family for both public branches."""

from functools import partial

from .opening_public_discovery_defense_coverage import collect
from .opening_public_fork_later import branches
from .opening_public_mate_coverage import coverage, finish, unavailable
from .opening_public_proof_coverage import _selected
from .opening_public_proof_source import MAX_GAMES

COUNTS = (
    "checked",
    "finished",
    "unvisited",
    "unfinished",
    "unresolved",
    "oversized",
    "no_nomination",
)


def branch(db, binding, move, deadline, *, family):
    if binding["control"] == "unknown":
        return unavailable("nominal_context_unknown")
    found = _selected(db, binding, move, deadline)
    if found is None:
        return unavailable("deadline")
    rows, context = found
    selected = rows[:MAX_GAMES]
    result = coverage(context, selected, len(rows) > MAX_GAMES, binding, kind=family)
    result.update(dict.fromkeys(COUNTS, 0))
    collect(db, selected, binding, move, family, deadline, result)
    return finish(result)


def evaluate(index, identity, start, deadline, family):
    binding = {**identity, "index_sha256": identity["policy"][family]["index_sha256"]}
    result, sample = branches(index, binding, deadline, brancher=partial(branch, family=family))
    return result, sample, None
