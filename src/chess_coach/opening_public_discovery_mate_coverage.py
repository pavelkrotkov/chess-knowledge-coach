"""Aggregate completed and interrupted public discovery inspections."""

import sqlite3
import time

from .opening_public_discovery_mate_game import inspect
from .opening_public_mate_coverage import finish, record


def collect(db, rows, binding, move, start, deadline, result):
    for number, row in enumerate(rows):
        try:
            item = inspect(db, row, binding, move, start, deadline)
        except (TimeoutError, sqlite3.OperationalError):
            if time.monotonic() < deadline:
                raise
            result["unfinished_games"] = len(rows) - number
            finish(result, remaining=result["unfinished_games"])
            return
        except (ValueError, TypeError, KeyError, IndexError):
            result["unsupported"] += 1
            result["preparation_incomplete"] += 1
            continue
        record(result, item)
        for key in ("roots_checked", "roots_unvisited", "positions_unvisited"):
            result[key] += item.get(key, 0)
        if item.get("interrupted", False):
            result["unfinished_games"] = len(rows) - number
            result["interrupted"] = True
            finish(result, remaining=len(rows) - number - 1)
            return
