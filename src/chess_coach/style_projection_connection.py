"""Keep the deadline active across nested progress-handler changes."""

import sqlite3
import time

from .style_projection_cursor import Cursor


class Connection:
    def __init__(self, connection, budget):
        self.connection = connection
        self.budget = budget

    def execute(self, statement, parameters=()):
        self.budget.check()
        try:
            return Cursor(self.connection.execute(statement, parameters), self.budget)
        except sqlite3.Error:
            self.budget.failed = True
            raise

    def cursor(self):
        self.budget.check()
        return Cursor(self.connection.cursor(), self.budget)

    def set_progress_handler(self, handler, steps):
        def guarded():
            return int(time.monotonic() >= self.budget.deadline or bool(handler and handler()))

        interval = min(steps, 1000) if handler and steps > 0 else 1000
        self.connection.set_progress_handler(guarded, interval)

    def __getattr__(self, name):
        return getattr(self.connection, name)
