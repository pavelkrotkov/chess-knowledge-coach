"""One serial request at a time under the already held transport lock."""

import os
import sqlite3
import stat
from contextlib import closing
from threading import Lock

from .db import Database
from .objective_contract import OWNED_HISTORY
from .objective_fork_contract import MISS_OBJECTIVE, MISS_VERSION
from .practice_boundary import CORPUS, OWNER, identity, layout, require, seal


def _native(connection):
    require(connection.execute("PRAGMA user_version").fetchone()[0] == 42)
    # The independent whole-file pin includes the qualified native schema.
    # Also reject a legacy database with a relabelled version at the point
    # of use. The two filtered indexes arrived with fork scheduling.
    indexes = connection.execute(
        "SELECT name FROM sqlite_schema WHERE type='index' AND tbl_name='training_items'"
    )
    require({"idx_curriculum_fork_due", "idx_curriculum_fork_scheduled"} <= {r[0] for r in indexes})
    corpus = connection.execute("SELECT version FROM puzzle_corpora")
    require([row[0] for row in corpus] == [CORPUS])
    owners = connection.execute("SELECT DISTINCT subject FROM evidence_mappings")
    require([row[0] for row in owners] == [OWNER])
    _check_sessions(connection)


def _check_sessions(connection):
    invalid = connection.execute(
        """SELECT 1 FROM unified_sessions WHERE subject IS NOT ?
           OR source_type IS NOT 'own-game' OR source_version IS NOT ? LIMIT 1""",
        (OWNER, MISS_VERSION),
    )
    require(invalid.fetchone() is None)
    invalid = connection.execute(
        """SELECT 1 FROM objective_requests WHERE subject IS NOT ?
           OR objective_version IS NOT ? OR history_mode IS NOT ? LIMIT 1""",
        (OWNER, MISS_OBJECTIVE, OWNED_HISTORY),
    )
    require(invalid.fetchone() is None)


def _bound(path):
    info = path.lstat()
    require(stat.S_ISSOCK(info.st_mode) and info.st_uid == os.getuid())
    require(not info.st_mode & 0o077 and info.st_nlink == 1)
    return identity(info)


def _stamp(choice):
    info = choice.database.lstat()
    return info.st_size, info.st_ctime_ns, info.st_mtime_ns


class Store:
    def __init__(self, choice, descriptor, expected):
        self.choice = choice
        self.descriptor = descriptor
        self.ids = layout(choice, descriptor)
        self.stamp = _stamp(choice)
        require(seal(choice, self.ids) == expected)
        self.serial = Lock()
        self.active = True
        # Waitress creates the socket only after application construction.
        # Pin its first authenticated observation until the server stops.
        self.bound = None
        # Cold, rollback-mode, externally qualified and without companions.
        uri = choice.database.as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            _native(connection)
        self.check()

    def check(self):
        require(self.active and self.ids == layout(self.choice, self.descriptor))
        require(self.stamp == _stamp(self.choice))

    def verify(self):
        # Writes on this connection advance the stamp but must never change identity.
        require(self.active and self.ids == layout(self.choice, self.descriptor))
        current = _bound(self.choice.socket)
        require(self.bound in (None, current))
        self.bound = current

    def open(self):
        # Check under the serial guard on both sides of mode=rw. No view
        # receives the connection until both checks and the native reads pass.
        self.verify()
        require(self.stamp == _stamp(self.choice))
        db = Database(self.choice.database, existing_only=True, capture_root=self.choice.root)
        try:
            self.check()
            require(db.capture_root == self.choice.root)
            db.connection.execute("PRAGMA temp_store=MEMORY")
            require(db.connection.execute("PRAGMA journal_mode").fetchone()[0] == "delete")
            _native(db.connection)
            self.check()
            return db
        except BaseException:
            db.close()
            raise

    def finish(self, db):
        db.close()
        # Only our own completed transaction may advance the file stamp.
        self.stamp = _stamp(self.choice)
        self.verify()

    def stop(self):
        # Drain an in-flight handler before giving up the inherited lock.
        # A delayed request can never reopen a store after shutdown.
        with self.serial:
            self.active = False
