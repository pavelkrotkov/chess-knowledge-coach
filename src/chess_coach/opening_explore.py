"""Find one bounded, source-verified repeated opening branch."""

import time

from .opening_explore_group import group
from .opening_explore_nomination import candidates, ranked
from .opening_explore_recent import recent
from .opening_explore_request import budget as request_budget
from .opening_explore_request import initial as initial_report

GROUP_LIMIT = 3
CHECK_LIMIT = 8
TOTAL_SECONDS = 25


def explore(db, learner, *, deadline=None, _budget=None):
    budget = request_budget(db, deadline, _budget, TOTAL_SECONDS)
    with budget.scope(snapshot=False):
        rows, coverage = recent(db, learner)
    groups, scanned, incomplete = candidates(db, rows, budget)
    nominations = ranked(groups)
    report = initial_report(rows, coverage, scanned, incomplete, nominations, budget)
    cache = report["_cache"]
    for key, items in nominations[:GROUP_LIMIT]:
        if report["occurrences_checked"] >= CHECK_LIMIT or time.monotonic() >= budget.expires:
            report["partial"] = True
            break
        report["groups_checked"] += 1
        branch = group(db, learner, key, items, budget, cache, report, CHECK_LIMIT)
        if branch:
            report["branch"] = branch
            break
    if db.connection.execute("PRAGMA data_version").fetchone()[0] != budget.version:
        raise ValueError("opening sample changed")
    from .opening_branch_canonical import capture

    report["_target_selection"] = capture(db, learner, report)
    return report
