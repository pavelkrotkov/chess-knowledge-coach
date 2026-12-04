"""Prepare bounded major-piece mate tasks for both public branches."""

from functools import partial

from .opening_public_fork_later import branches
from .opening_public_major_mate_game import inspect
from .opening_public_mate import _collect
from .opening_public_mate_coverage import coverage, finish, record, unavailable
from .opening_public_proof_coverage import _selected
from .opening_public_proof_source import MAX_GAMES


def _record(result, item):
    result["applicable"] += item["applicable"]
    record(result, item)


def branch(db, binding, move, deadline, *, start):
    if binding["control"] == "unknown":
        return unavailable("nominal_context_unknown")
    found = _selected(db, binding, move, deadline)
    if found is None:
        return unavailable("deadline")
    rows, context = found
    selected = rows[:MAX_GAMES]
    result = coverage(context, selected, len(rows) > MAX_GAMES, binding, kind="major_mate")
    result["applicable"] = 0
    _collect(
        db, selected, binding, move, start, deadline, result, inspector=inspect, recorder=_record
    )
    return finish(result)


def evaluate(index, identity, start, deadline):
    binding = {**identity, "index_sha256": identity["policy"]["major_mate"]["index_sha256"]}
    result, sample = branches(index, binding, deadline, brancher=partial(branch, start=start))
    return result, sample, None
