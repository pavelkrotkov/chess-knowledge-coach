"""Reuse exact canonical prefixes only for privately owned report graphs."""

import hashlib

from . import classification_inputs, style_projection_graph
from .fact_fingerprint import canonical


def fingerprints(db, graphs, check):
    prefixes = {}
    exposed = set()

    def fingerprint(dataset, game_id, graph, scoped):
        if scoped:
            prefixes.pop(dataset, None)
            exposed.add(dataset)
            return None
        if (
            dataset in exposed
            or type(graph) is not dict
            or graphs.get(dataset) is not graph
            or set(graph) != {"edges", "nodes"}
        ):
            prefixes.pop(dataset, None)
            exposed.add(dataset)
            return None
        if dataset not in prefixes:
            prefixes[dataset] = hashlib.sha256(
                (canonical(graph)[:-1] + ',"positions":').encode("utf-8")
            )
        state = prefixes[dataset].copy()
        state.update(
            (canonical(classification_inputs.position_input(db, game_id)) + "}").encode("utf-8")
        )
        check()
        if style_projection_graph.CURRENT.get() is not None:
            prefixes.pop(dataset, None)
            exposed.add(dataset)
            return None
        return state.hexdigest()

    return fingerprint
