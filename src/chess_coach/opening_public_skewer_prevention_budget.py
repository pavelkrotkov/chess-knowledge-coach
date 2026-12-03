"""Count every candidate and kernel evaluation against one game's limits."""

import time

from .opening_public_skewer_prevention_policy import CALLS_PER_GAME, PROBES_PER_GAME


class Incomplete(Exception):
    """The bounded observation cannot determine the remaining work."""


class Budget:
    def __init__(self, deadline):
        self.deadline = deadline
        self.probes = 0
        self.calls = 0
        self.oversized = 0
        self.unresolved = 0

    def check(self):
        if time.monotonic() >= self.deadline:
            raise Incomplete("deadline")

    def probe(self):
        self.check()
        if self.probes >= PROBES_PER_GAME:
            raise Incomplete("geometry limit")
        self.probes += 1

    def call(self):
        self.check()
        if self.calls >= CALLS_PER_GAME:
            raise Incomplete("kernel limit")
        self.calls += 1
