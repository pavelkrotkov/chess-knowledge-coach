"""Accumulate independently selected rook-game observations and coverage."""

import sqlite3
import time

from .opening_public_mate_coverage import finish, record
from .opening_public_rook_game import inspect_game


def collect(db, rows, binding, move, start, deadline, result):
    for number, row in enumerate(rows):
        try:
            item = inspect_game(db, row, binding, move, start, deadline)
        except (TimeoutError, sqlite3.OperationalError):
            if time.monotonic() < deadline:
                raise
            finish(result, remaining=len(rows) - number)
            return
        except (ValueError, TypeError, KeyError, IndexError):
            result["unsupported"] += 1
            result["preparation_incomplete"] += 1
            continue
        result["applicable"] += item["applicable"]
        result["exchange_nodes"] += item["exchange_nodes"]
        record(result, item)
