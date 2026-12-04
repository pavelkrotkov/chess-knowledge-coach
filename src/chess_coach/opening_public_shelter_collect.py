"""Aggregate bounded game results while preserving unfinished observations."""

import sqlite3
import time

from .opening_public_mate_coverage import finish, record
from .opening_public_shelter_game import inspect

COUNTS = ("checked", "unvisited", "unfinished", "probes", "calls", "oversized", "unresolved")


def collect(db, rows, binding, move, deadline, result):
    for number, row in enumerate(rows):
        try:
            item = inspect(db, row, binding, move, deadline)
        except (TimeoutError, sqlite3.OperationalError):
            if time.monotonic() < deadline:
                raise
            finish(result, remaining=len(rows) - number)
            return
        except (ValueError, TypeError, KeyError, IndexError):
            result["preparation_incomplete"] += 1
            continue
        record(result, item)
        for name in COUNTS:
            result[name] += item.get(name, 0)
