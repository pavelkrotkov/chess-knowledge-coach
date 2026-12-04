"""Scan the fixed recurrence families once under a shared request account."""

from .opening_branch_target_account import Account as Account
from .opening_branch_target_collector import Collector
from .opening_branch_target_summary import summarize
from .recurrence_skills import PAIRS


def collect(db, learner, scope, nominal, budget, *, account=None):
    work = Collector(db, learner, scope, nominal, budget, account=account)
    unvisited = []
    fork_pair = ("fork", "execute")
    pairs = (fork_pair, *(pair for pair in PAIRS if pair != fork_pair))
    for index, pair in enumerate(pairs):
        if not work.pair(pair):
            work.incomplete = True
            unvisited.extend(pairs[index + int(work.started) :])
            break
    budget.check()
    owned = {
        "targets": summarize(work.groups, nominal),
        "examined": work.examined,
        "incomplete": work.incomplete,
        "unvisited": unvisited,
        "excluded": dict(work.excluded),
        "unknown": dict(work.unknown),
    }
    fork_items = work.fork.result()
    return owned, fork_items
