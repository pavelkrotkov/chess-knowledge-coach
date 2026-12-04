"""Retain the precise checked style inputs for finite private confirmation."""

import sqlite3
import sys

import chess

from .opening_integrated_public_capture import Capture
from .opening_study_source import fingerprint
from .style_projection_budget import Unavailable
from .style_projection_engine import check_engines
from .style_projection_environment import check_tree


class Watch:
    def __init__(self):
        self.slots = {}
        self.roots = []
        self.directories = []
        self.files = []
        self.engines = []
        self.cpu = None
        self.runtime = None
        self.poisoned = False

    observe = Capture.observe

    def tree(self, origins, directories, files):
        self.roots = origins
        self.directories = directories
        self.files = files
        self.runtime = (sys.version, sqlite3.sqlite_version, chess.__version__)

    def check(self, check):
        from .style_projection_cpu import value as cpu_value

        check()
        if self.poisoned or self.cpu is None or self.runtime is None:
            raise Unavailable("projection capture unavailable")
        if self.runtime != (sys.version, sqlite3.sqlite_version, chess.__version__):
            raise Unavailable("projection runtime changed")
        check_tree(self.roots, self.directories, self.files, check)
        check_engines(self.engines, check)
        paths = tuple(self.slots)
        if fingerprint(paths) != [self.slots[path] for path in paths]:
            raise Unavailable("projection slot changed")
        if cpu_value(check) != self.cpu:
            raise Unavailable("projection CPU changed")
        check()
