"""Hold the owned projection's independent connection through final encoding."""

from contextlib import contextmanager

from .opening_integrated_database import database as bound_database
from .opening_integrated_projection_confirm import confirm
from .opening_public_proof_files import latest
from .style_projection_budget import Budget
from .style_projection_capture import capture
from .style_projection_contract import PREFIX, VERSION
from .style_projection_contract import key as binding_key
from .style_projection_size import check as check_size
from .tactical_study_path import planning


class Projection:
    def __init__(self, db, root, subject, deadline, public_database):
        self.db = db
        self.budget = Budget(deadline)
        self.binding, _, self.engines, self.generation, self.identity = capture(
            db, subject, self.budget
        )
        if self.binding["database"] != public_database:
            raise ValueError("projection database differs")
        directory, _ = planning(root, subject)
        self.key = binding_key(self.binding, subject)
        self.directory = directory
        self.value = latest(directory, self.key, prefix=PREFIX)
        if self.value is not None:
            if self.value.get("version") != VERSION:
                raise ValueError("projection version differs")
            check_size(self.value)

    def confirm(self):
        confirm(self)


@contextmanager
def projection(root, subject, database, deadline, public_database):
    with bound_database(root, subject, selected=database) as (db, opened):
        if opened != public_database:
            raise ValueError("projection database handle differs")
        yield Projection(db, root, subject, deadline, public_database)
