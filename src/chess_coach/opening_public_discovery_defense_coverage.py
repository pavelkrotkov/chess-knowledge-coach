"""Collect completed and interrupted public discovery-defense games."""

import sqlite3
import time

from .opening_public_discovery_defense_game import inspect
from .opening_public_mate_coverage import finish, record


def collect(db, rows, binding, move, family, deadline, result):
    for number, row in enumerate(rows):
        try:
            item = inspect(db, row, binding, move, family, deadline)
        except (TimeoutError, sqlite3.OperationalError):
            if time.monotonic() < deadline:
                raise
            finish(result, remaining=len(rows) - number)
            return
        except (ValueError, TypeError, KeyError, IndexError):
            result["preparation_incomplete"] += 1
            continue
        record(result, item)
        for key in (
            "checked",
            "finished",
            "unvisited",
            "unfinished",
            "unresolved",
            "oversized",
            "no_nomination",
        ):
            result[key] += item.get(key, 0)
