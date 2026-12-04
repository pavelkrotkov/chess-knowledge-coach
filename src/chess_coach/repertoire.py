"""Read-only descriptive repertoire over current classifications."""

from types import SimpleNamespace

from . import classification_inputs
from .opening_snapshot import SOURCE, VERSION
from .recurrence_snapshot import read_snapshot
from .repertoire_game import game_detail as game_detail
from .repertoire_game import game_report
from .repertoire_groups import groups
from .repertoire_limit import MAX_GAMES
from .repertoire_recurring import recurring
from .style_time_candidates import recent_games


def _graph_context(db, connection):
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

    def graph_for(dataset):
        check()

        def load():
            if dataset not in graphs:
                graphs[dataset] = classification_inputs.opening_graph(db, dataset)
            return graphs[dataset]

        graph = classification_inputs.projection_graph(connection, dataset, load)
        check()
        return graph

    return graph_for, check


def repertoire_report(db, learner):
    connection = db.connection
    with read_snapshot(SimpleNamespace(connection=connection)):
        graph_for, check = _graph_context(db, connection)
        rows, coverage = recent_games(db, learner, limit=MAX_GAMES)
        games = [
            {
                **game_report(db, game, color, learner, graph_for=graph_for),
                "played_at": game["projected_start"],
            }
            for game, color in rows
        ]
        dataset = connection.execute(
            "SELECT id,version,source_url,content_revision FROM opening_datasets WHERE version=? AND source_url=?",
            (VERSION, SOURCE),
        ).fetchone()
        check()
    return {
        "dataset": dict(dataset) if dataset else None,
        "expected_dataset": {"version": VERSION, "source_url": SOURCE},
        "games": games,
        "game_limit_reached": coverage["game_limit_reached"],
        "scan_limit_reached": False,
        "time_coverage": coverage,
        "position_limit_games": sum(g["positions_truncated"] for g in games),
        "unclassified": sum(g["opening"] is None for g in games),
        "stale": sum(g["classification_stale"] for g in games),
        "unknown": sum(bool(g["opening"]) and not g["opening"]["position_key"] for g in games),
        "groups": groups(games),
        "recurring": recurring(games),
    }
