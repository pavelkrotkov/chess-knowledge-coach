"""Collect bounded prevention observations for one public branch."""

import sqlite3
import time

from .opening_public_mate_coverage import coverage, finish, record, unavailable
from .opening_public_proof_coverage import _selected
from .opening_public_proof_source import MAX_GAMES
from .opening_public_skewer_prevention_game import inspect

COUNTS = ("checked", "unvisited", "unfinished", "probes", "calls", "oversized", "unresolved")


def _collect(db, rows, binding, move, deadline, result):
    for number, row in enumerate(rows):
        try:
            item = inspect(db, row, binding, move, deadline)
        except (TimeoutError, sqlite3.OperationalError):
            if time.monotonic() < deadline:
                raise
            finish(result, remaining=len(rows) - number)
            return
        except (ValueError, TypeError, KeyError, IndexError):
            result["unsupported"] += 1
            result["preparation_incomplete"] += 1
            continue
        record(result, item)
        for name in COUNTS:
            result[name] += item.get(name, 0)


def branch(db, binding, move, deadline):
    if binding["control"] == "unknown":
        return unavailable("nominal_context_unknown")
    found = _selected(db, binding, move, deadline)
    if found is None:
        return unavailable("deadline")
    rows, context = found
    selected = rows[:MAX_GAMES]
    result = coverage(context, selected, len(rows) > MAX_GAMES, binding, kind="skewer_prevention")
    result.update(dict.fromkeys(COUNTS, 0))
    _collect(db, selected, binding, move, deadline, result)
    return finish(result)
