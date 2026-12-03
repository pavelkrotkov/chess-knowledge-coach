"""Bound every row returned by the owned projection's read-only connection."""

import time

FIELD_BYTES = 1_048_576
TOTAL_BYTES = 16_777_216
MAX_ROWS = 50_000
READER_SECONDS = 12


class Unavailable(ValueError):
    """A current projection cannot be safely prepared or read."""


class Budget:
    def __init__(self, deadline):
        self.deadline = deadline
        self.rows = 0
        self.bytes = 0
        self.failed = False
        self.snapshot_version = 0

    def check(self):
        if self.failed:
            raise Unavailable("source limit")
        if time.monotonic() >= self.deadline:
            self.failed = True
            raise Unavailable("deadline")

    def row(self, row):
        if row is None:
            return None
        self.check()
        self.rows += 1
        for value in row:
            size = (
                len(value.encode("utf-8"))
                if isinstance(value, str)
                else (len(value) if isinstance(value, bytes) else 8)
            )
            if size > FIELD_BYTES:
                self.failed = True
                raise Unavailable("field limit")
            self.bytes += size
        if self.rows > MAX_ROWS or self.bytes > TOTAL_BYTES:
            self.failed = True
            raise Unavailable("source limit")
        return row
