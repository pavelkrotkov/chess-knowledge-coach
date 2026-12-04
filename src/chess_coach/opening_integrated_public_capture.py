"""Retain finite authority for the exact public sources already read."""

from .opening_full_history_build import INDEX_NAME as FULL_INDEX
from .opening_integrated_database import _identity
from .opening_public_slot_observer import captured
from .opening_recent_source import INDEX_NAME, MANIFEST_NAME, PREFIX_NAME
from .opening_study_source import fingerprint


def _directory(path):
    info = path.lstat()
    return info.st_dev, info.st_ino, info.st_mode, info.st_uid


class Capture:
    def __init__(self, db, directory):
        self.db = db
        self.directory = directory
        self.directory_identity = _directory(directory)
        self.database_identity = _identity(db.path)[:3]
        self.generation = db.connection.execute("PRAGMA data_version").fetchone()[0]
        self.inputs = tuple(
            directory / name for name in (INDEX_NAME, PREFIX_NAME, MANIFEST_NAME, FULL_INDEX)
        )
        self.sources = fingerprint(self.inputs)
        self.slots = {}
        self.poisoned = False
        self.state = "unconfirmed"

    observe = captured

    def check(self, deadline):
        deadline()
        if self.poisoned or self.state not in {"bound", "missing_required"}:
            raise ValueError("public source unavailable")
        paths = tuple(self.slots)
        sources = (
            _directory(self.directory),
            fingerprint(self.inputs),
            fingerprint(paths),
        )
        expected = (
            self.directory_identity,
            self.sources,
            [self.slots[path] for path in paths],
        )
        if sources != expected:
            raise ValueError("public source changed")
        if (
            _identity(self.db.path)[:3],
            self.db.connection.execute("PRAGMA data_version").fetchone()[0],
        ) != (self.database_identity, self.generation):
            raise ValueError("opening database changed")
        deadline()
