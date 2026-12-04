"""Collect current evidence with one shared row and game-work account."""

from .opening_branch_target_admission import accept
from .opening_branch_target_cohort import Cohort, shared_pair
from .opening_branch_target_rows import rows as bounded_rows

MAX_EXAMINED = 300


class Collector(Cohort):
    def pair(self, pair):
        self.started = False
        if self.account is not None:
            return shared_pair(self, pair)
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
        self.started = True
        self.incomplete |= truncated
        self.fork.start(pair, truncated)
        for row in rows:
            accept(self, pair, row)
        return self.examined < MAX_EXAMINED - 1
