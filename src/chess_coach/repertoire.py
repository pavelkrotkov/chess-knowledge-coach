"""Read-only descriptive repertoire over current classifications."""

from types import SimpleNamespace

from .opening_snapshot import SOURCE, VERSION
from .recurrence_snapshot import read_snapshot
from .repertoire_game import game_detail as game_detail
from .repertoire_game import game_report
from .repertoire_graph_context import graph_context
from .repertoire_groups import groups
from .repertoire_limit import MAX_GAMES
from .repertoire_recurring import recurring
from .style_time_candidates import recent_games


def repertoire_report(db, learner):
    connection = db.connection
    with read_snapshot(SimpleNamespace(connection=connection)):
        graph_for, check = graph_context(db, connection)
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
