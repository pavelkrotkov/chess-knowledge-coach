"""Own a cohort accumulator and its shared-account pair handling."""

from collections import Counter

from .opening_branch_target_admission import accept
from .opening_branch_target_legacy_fork import LegacyFork


class Cohort:
    def __init__(self, db, learner, scope, nominal, budget, account=None):
        self.db, self.learner, self.scope = db, learner, scope
        self.nominal, self.budget, self.account = nominal, budget, account
        self.selected = {
            item.game_id: {"game_key": item.game_key, "ply": item.ply} for item in scope.occurrences
        }
        self.groups = {}
        self.cache = account.cache if account is not None else {}
        self.parts = account.parts if account is not None else {}
        self.excluded, self.unknown, self.seen = Counter(), Counter(), set()
        self.examined, self.incomplete = 0, nominal == "unknown"
        self.fork = LegacyFork()
        if self.incomplete:
            self.unknown["nominal context unavailable"] += 1


def shared_pair(self, pair):
    account = self.account
    if account is None:
        raise ValueError("shared account unavailable")
    packet = account.pair(pair)
    if packet is None:
        self.incomplete = True
        return False
    rows, truncated = packet
    self.started = True
    self.examined = account.examined
    self.incomplete |= truncated or account.incomplete
    self.fork.start(pair, truncated)
    for row in rows:
        accept(self, pair, row)
    return True
