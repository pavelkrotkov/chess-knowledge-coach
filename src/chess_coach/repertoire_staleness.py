"""Validate the exact source fingerprint of a game opening classification."""

from .classification_inputs import opening_input
from .fact_fingerprint import canonical, digest


def stale(db, game_id, opening, *, graph=None, graph_for=None):
    value = None
    if graph_for is not None:
        graph, value = graph_for(opening["dataset_id"], game_id)
    if value is None:
        if graph is None:
            value = opening_input(db, game_id, opening["dataset_id"])
        else:
            value = opening_input(db, game_id, opening["dataset_id"], graph=graph)
    if opening["pipeline_generation"] is not None:
        value = digest(
            canonical({"base": value, "pipeline_generation": opening["pipeline_generation"]})
        )
    return value != opening["input_hash"]
