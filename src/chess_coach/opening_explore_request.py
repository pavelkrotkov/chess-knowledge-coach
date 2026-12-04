"""Initialize one bounded Explorer request and its selection accounting."""

import time

from .opening_queue_budget import BrowserBudget


def budget(db, deadline, existing, total_seconds):
    result = BrowserBudget(db) if existing is None else existing
    result.expires = min(result.expires, time.monotonic() + total_seconds)
    if deadline is not None:
        result.expires = min(result.expires, deadline)
    return result


def initial(rows, coverage, scanned, incomplete, nominations, budget):
    return {
        "sample": len(rows),
        "coverage": coverage,
        "scanned": scanned,
        "nominations": len(nominations),
        "groups_checked": 0,
        "occurrences_checked": 0,
        "duplicates": 0,
        "unavailable": 0,
        "deferred": 0,
        "partial": incomplete or scanned < len(rows),
        "branch": None,
        "_nominations": nominations,
        "_budget": budget,
        "_cache": {},
        "_version": budget.version,
        "_deadline": budget.expires,
    }
