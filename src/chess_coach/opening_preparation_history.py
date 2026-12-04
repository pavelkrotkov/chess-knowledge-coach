"""Select and fingerprint one bounded original-history sample."""

import os

from .analysis_positions import decisions
from .deep_selection_source import learner_key
from .fact_fingerprint import canonical, digest
from .opening_decision_budget import MAX_GAME_BYTES, MAX_POSITIONS
from .opening_preparation_graph import _key
from .opening_preparation_sample import project
from .opening_storage import position_key
from .style_schedule_budget import LIMIT as HISTORY_LIMIT
from .style_schedule_budget import BudgetExceeded
from .style_time_candidates import recent_games
from .style_time_projection import VERSION as TIME_VERSION

MAX_GAMES = 20


def _bounded(connection, game):
    return not connection.execute(
        "SELECT 1 FROM positions WHERE game_id=? LIMIT 1 OFFSET ?",
        (game["id"], MAX_POSITIONS),
    ).fetchone()


def _observed(connection, game):
    positions, edges = set(), set()
    for row, board in decisions(connection, game):
        if not board.is_valid():
            raise ValueError("game history unavailable")
        parent = position_key(board)
        replay = board.copy()
        replay.push_uci(row["uci"])
        child = position_key(replay)
        positions.update((_key(parent), _key(child)))
        edges.add(_key([parent, row["uci"], child]))
    return positions, edges


def _checked_game(connection, game):
    if not _bounded(connection, game):
        return None
    try:
        return _observed(connection, game)
    except ValueError:
        return None


# An observed move belongs to the checked game, not necessarily the learner.
# Missing metadata or any skipped game prevents a negative coverage claim.
def selection(db, learner):
    return recent_games(db, learner, limit=MAX_GAMES, max_game_bytes=MAX_GAME_BYTES)


def sampled(db, learner, color, *, partial=False, selected=None):
    games, flags = selection(db, learner) if selected is None else selected
    flags = dict(flags)
    positions, edges, checked, skipped = set(), set(), 0, 0
    identities = []
    for game, side in games:
        if side != color:
            continue
        identities.append((game["id"], game["projected_start"], digest(game["pgn"])))
        try:
            values = _checked_game(db.connection, game)
        except BudgetExceeded:
            if not partial:
                raise
            flags = {**flags, "history_incomplete": True}
            break
        if values is None:
            skipped += 1
            continue
        positions.update(values[0])
        edges.update(values[1])
        checked += 1
    database = os.stat(db.path)
    binding = digest(
        canonical(
            {
                "database": [str(db.path), database.st_dev, database.st_ino],
                "learner": learner_key(learner),
                "color": color,
                "games": identities,
                "positions": sorted(positions),
                "edges": sorted(edges),
                "flags": flags,
                "checked": checked,
                "skipped": skipped,
                "time_projection": TIME_VERSION,
                "limits": [MAX_GAMES, MAX_POSITIONS, MAX_GAME_BYTES, HISTORY_LIMIT],
            }
        )
    )
    return positions, edges, checked, skipped, flags, binding


def observed(db, learner, color, *, selected=None):
    return sampled(db, learner, color, selected=selected)[:5]


def coverage(db, learner, color, graph, *, sample=None):
    values = sample or sampled(db, learner, color)
    limits = {
        "games": MAX_GAMES,
        "positions_per_game": MAX_POSITIONS,
        "pgn_bytes": MAX_GAME_BYTES,
        "history_steps": HISTORY_LIMIT,
    }
    return project(graph, values, limits, TIME_VERSION)
