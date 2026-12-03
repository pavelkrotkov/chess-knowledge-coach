"""Collect current evidence with one shared row and game-work account."""

from collections import Counter

from .opening_branch_target_admission import accept
from .opening_branch_target_legacy_fork import LegacyFork
from .opening_branch_target_rows import rows as bounded_rows

MAX_EXAMINED = 300


class Collector:
    def __init__(self, db, learner, scope, nominal, budget):
        self.db, self.learner, self.scope = db, learner, scope
        self.nominal, self.budget = nominal, budget
        self.selected = {
            item.game_id: {"game_key": item.game_key, "ply": item.ply} for item in scope.occurrences
        }
        self.groups, self.cache, self.parts = {}, {}, {}
        self.excluded, self.unknown, self.seen = Counter(), Counter(), set()
        self.examined, self.incomplete = 0, nominal == "unknown"
        self.fork = LegacyFork()
        if self.incomplete:
            self.unknown["nominal context unavailable"] += 1

    def pair(self, pair):
        remaining = MAX_EXAMINED - self.examined
        if remaining < 2:
            self.incomplete = True
            return False
        self.budget.check()
        with self.budget.scope(snapshot=False):
            rows, truncated = bounded_rows(
                self.db,
                self.learner,
                pair,
                [item.game_id for item in self.scope.occurrences],
                remaining - 1,
            )
        self.examined += len(rows) + int(truncated)
        self.incomplete |= truncated
        self.fork.start(pair, truncated)
        for row in rows:
            accept(self, pair, row)
        return self.examined < MAX_EXAMINED - 1
