"""Bound rows returned through the producer connection."""

import sqlite3


class Cursor:
    def __init__(self, cursor, budget):
        self.cursor = cursor
        self.budget = budget

    def execute(self, statement, parameters=()):
        self.budget.check()
        try:
            self.cursor.execute(statement, parameters)
        except sqlite3.Error:
            self.budget.failed = True
            raise
        return self

    def fetchone(self):
        try:
            return self.budget.row(self.cursor.fetchone())
        except sqlite3.Error:
            self.budget.failed = True
            raise

    def fetchall(self):
        return list(self)

    def fetchmany(self, size=None):
        limit = self.cursor.arraysize if size is None else size
        result = []
        for _ in range(limit):
            row = self.fetchone()
            if row is None:
                break
            result.append(row)
        return result

    def __iter__(self):
        while (row := self.fetchone()) is not None:
            yield row

    def __getattr__(self, name):
        return getattr(self.cursor, name)
