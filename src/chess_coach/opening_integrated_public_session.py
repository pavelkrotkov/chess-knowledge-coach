"""Retain one validated public binding for a single aggregate request."""

import sqlite3
import time

from .fact_fingerprint import canonical, digest
from .opening_integrated_public_files import full
from .opening_integrated_public_select import selected
from .opening_public_proof_current import confirm
from .opening_public_proof_source import binding, check
from .style_schedule_budget import BudgetExceeded, history_budget
from .tactical_study_path import planning


class Session:
    def __init__(self, db, root, subject, game_id, position_id, alternative, deadline):
        self.db, self.root, self.subject = db, root, subject
        self.game_id, self.position_id, self.alternative = game_id, position_id, alternative
        self.deadline = deadline
        self.directory, _ = planning(root, subject)
        self.version = db.connection.execute("PRAGMA data_version").fetchone()[0]
        with history_budget(deadline=deadline):
            self.identity, self.index = binding(
                db, root, subject, game_id, position_id, alternative, deadline
            )
        self.full = full(root, subject, deadline)
        self.observed = []

    def read(self, kind, window):
        result = self._read(kind, window)
        self.observed.append((kind, window, digest(canonical(result))))
        return result

    def _read(self, kind, window):
        try:
            return selected(self, kind, window)
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            sqlite3.Error,
            TimeoutError,
            BudgetExceeded,
        ):
            if time.monotonic() >= self.deadline:
                raise TimeoutError("integrated source deadline") from None
            return None, None

    def confirm(self):
        for kind, window, previous in self.observed:
            if digest(canonical(self._read(kind, window))) != previous:
                raise ValueError("public preparation changed")
        confirm(
            self.db,
            self.root,
            self.subject,
            self.game_id,
            self.position_id,
            self.alternative,
            self.deadline,
            self.identity,
            self.index,
            self.full,
            self.version,
        )
        if self.full is None and full(self.root, self.subject, self.deadline) is not None:
            raise ValueError("full-history binding changed")
        check(self.deadline)
