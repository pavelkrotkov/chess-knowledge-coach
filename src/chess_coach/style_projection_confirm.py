"""Confirm readback source stability after rendering."""

from .style_projection_budget import Unavailable
from .style_projection_capture import _identity
from .style_projection_files import _identity as file_identity
from .style_projection_source import external


def confirmed(db, engines, binding, budget, generation, identity, result, *, watch=None):
    current = (
        external(db.connection, engines, budget)
        if watch is None
        else external(db.connection, engines, budget, watch=watch)
    )
    if current != binding["environment"]:
        return None
    current = budget.row(db.connection.execute("PRAGMA data_version").fetchone())[0]
    if current != generation or _identity(db.path) != identity:
        return None
    budget.check()
    return result


def retain_engine(watch, before, identity):
    from .style_projection_engine import engine_state

    path, expected = before
    if engine_state(path) != expected:
        raise Unavailable("engine changed")
    if identity is not None and file_identity(expected[1].stat()) != identity:
        raise Unavailable("engine changed")
    watch.engines.append((path, expected))
