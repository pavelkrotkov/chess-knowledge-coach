"""Confirm readback source stability after rendering."""

from .style_projection_capture import _identity
from .style_projection_source import external


def confirmed(db, engines, binding, budget, generation, identity, result):
    if external(db.connection, engines, budget) != binding["environment"]:
        return None
    current = budget.row(db.connection.execute("PRAGMA data_version").fetchone())[0]
    if current != generation or _identity(db.path) != identity:
        return None
    budget.check()
    return result
