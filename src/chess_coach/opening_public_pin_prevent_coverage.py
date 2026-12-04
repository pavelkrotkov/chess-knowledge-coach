"""Keep independent origin and per-game pin coverage."""

import sqlite3
import time

from .opening_public_mate_coverage import finish, record
from .opening_public_pin_prevent_game import inspect
from .opening_public_prevention_observe import ProofLimit


def collect(db, rows, binding, move, origin, start, deadline, check, charge, result):
    for number, row in enumerate(rows):
        try:
            item = inspect(db, row, binding, move, origin, start, deadline, check, charge)
        except ProofLimit:
            result["proof_limit"] = True
            finish(result, remaining=len(rows) - number)
            return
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
        for name in ("positions_inspected", "positions_unvisited", "roots_nominated"):
            result[name] += item.get(name, 0)
        if item.get("interrupted"):
            result["interrupted"] = True
            result["proof_limit"] = item.get("proof_limit", False)
            finish(result, remaining=len(rows) - number - 1)
            return
