"""Share the already-fingerprinted graph only inside one producer snapshot."""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

CURRENT: ContextVar[tuple[Any, Any, Any] | None] = ContextVar(
    "style_projection_graph", default=None
)


@contextmanager
def graph_scope(connection, graphs, budget):
    if not connection.in_transaction:
        raise ValueError("graph scope requires a read snapshot")
    token = CURRENT.set((connection, graphs, budget))
    try:
        yield
    finally:
        CURRENT.reset(token)


def graph(connection, dataset, load):
    state = CURRENT.get()
    if state is None:
        return load()
    if state[0] is not connection or not connection.in_transaction or dataset not in state[1]:
        state[2].failed = True
        raise ValueError("graph source unavailable")
    return state[1][dataset]
