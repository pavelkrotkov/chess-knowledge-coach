"""Share bounded recurrence-query and checked-source work across parents."""

from .opening_branch_target_collector import MAX_EXAMINED
from .opening_branch_target_rows import rows as bounded_rows


class Account:
    """Share bounded query, replay and marker work across early parents."""

    def __init__(self, db, learner, games, budget):
        self.db, self.learner, self.budget = db, learner, budget
        self.games = sorted(set(games))
        if not 1 <= len(self.games) <= 100:
            raise ValueError("early evidence cohort unavailable")
        self.rows, self.cache, self.parts, self.validated = {}, {}, {}, {}
        self.examined, self.incomplete = 0, False

    def pair(self, pair):
        if pair in self.rows:
            return self.rows[pair]
        remaining = MAX_EXAMINED - self.examined
        if remaining < 2:
            self.incomplete = True
            return None
        self.budget.check()
        with self.budget.scope(snapshot=False):
            values, truncated = bounded_rows(
                self.db, self.learner, pair, self.games, remaining - 1, max_games=100
            )
        self.examined += len(values) + int(truncated)
        self.incomplete |= truncated
        self.rows[pair] = values, truncated
        return self.rows[pair]
