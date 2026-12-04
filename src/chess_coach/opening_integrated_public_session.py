"""Retain one validated public binding for a single aggregate request."""

import sqlite3
import time

from .fact_fingerprint import canonical, digest
from .opening_integrated_public_capture import Capture
from .opening_integrated_public_files import full
from .opening_integrated_public_select import selected
from .opening_integrated_public_session_confirm import confirm_session
from .opening_public_proof_files import observe_slots
from .opening_public_proof_source import binding, check
from .style_schedule_budget import BudgetExceeded, history_budget
from .tactical_study_path import planning


class Session:
    def __init__(
        self,
        db,
        root,
        subject,
        game_id,
        position_id,
        alternative,
        deadline,
        *,
        finite_capture=False,
    ):
        self.db, self.root, self.subject = db, root, subject
        self.game_id, self.position_id, self.alternative = game_id, position_id, alternative
        self.deadline = deadline
        self.directory, _ = planning(root, subject)
        self.capture = (
            finite_capture
            if isinstance(finite_capture, Capture)
            else Capture(db, self.directory)
            if finite_capture
            else None
        )
        self.version = db.connection.execute("PRAGMA data_version").fetchone()[0]
        with history_budget(deadline=deadline):
            self.identity, self.index = binding(
                db, root, subject, game_id, position_id, alternative, deadline
            )
        self.full = full(root, subject, deadline)
        self.observed = []
        if self.capture is not None:
            self.capture.state = "bound"
            self.capture.check(lambda: check(self.deadline))

    def read(self, kind, window):
        result = self._read(kind, window)
        self.observed.append((kind, window, digest(canonical(result))))
        return result

    def _read(self, kind, window):
        try:
            if self.capture is not None:
                with observe_slots(self.capture.observe):
                    return selected(self, kind, window)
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
            if self.capture is not None:
                self.capture.poisoned = True
            if time.monotonic() >= self.deadline:
                raise TimeoutError("integrated source deadline") from None
            return None, None

    def confirm(self):
        confirm_session(self, check)
