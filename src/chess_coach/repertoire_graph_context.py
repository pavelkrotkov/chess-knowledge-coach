"""Bind one report's graph source and fingerprints to its read snapshot."""

from . import classification_inputs, style_projection_graph
from .repertoire_fingerprint import fingerprints


def graph_context(db, connection):
    versions = (
        connection.total_changes,
        connection.execute("PRAGMA main.schema_version").fetchone()[0],
        connection.execute("PRAGMA temp.schema_version").fetchone()[0],
    )
    graphs = {}

    def check():
        current = (
            connection.total_changes,
            connection.execute("PRAGMA main.schema_version").fetchone()[0],
            connection.execute("PRAGMA temp.schema_version").fetchone()[0],
        )
        if db.connection is not connection or not connection.in_transaction or current != versions:
            raise ValueError("repertoire source changed")

    fingerprint = fingerprints(db, graphs, check)

    def graph_for(dataset, game_id):
        check()

        def load():
            if dataset not in graphs:
                graphs[dataset] = classification_inputs.opening_graph(db, dataset)
            return graphs[dataset]

        scoped = style_projection_graph.CURRENT.get() is not None
        graph = classification_inputs.projection_graph(connection, dataset, load)
        check()
        scoped = scoped or style_projection_graph.CURRENT.get() is not None
        return graph, fingerprint(dataset, game_id, graph, scoped)

    return graph_for, check
