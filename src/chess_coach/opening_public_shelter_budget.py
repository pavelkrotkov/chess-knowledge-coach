"""One bounded inspection account per original public game."""

import time

from .opening_public_shelter_policy import CALLS, PROBES


class Incomplete(Exception):
    """A deadline or explicit game limit prevents complete observation."""


class Budget:
    def __init__(self, deadline):
        self.deadline = deadline
        self.calls = 0
        self.probes = 0
        self.unresolved = 0

    def check(self):
        if time.monotonic() >= self.deadline:
            raise Incomplete("deadline")

    def call(self):
        self.check()
        if self.calls >= CALLS:
            raise Incomplete("call limit")
        self.calls += 1

    def probe(self):
        self.check()
        if self.probes >= PROBES:
            raise Incomplete("probe limit")
        self.probes += 1
