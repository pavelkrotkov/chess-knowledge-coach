"""Veto ambiguous imports, including replays with an edited start time."""

import re
from collections import Counter

from .learner_identity import normalize_identity
from .mastery_game_identity import identity
from .mastery_game_lookup import decisions_for_game
from .objective_source_budget import MAX_GAME_BYTES
from .style_time_projection import identities


def bounded_game(db, game_id):
    game = db.connection.execute(
        "SELECT * FROM games WHERE id=? AND length(CAST(pgn AS BLOB))<=?",
        (game_id, MAX_GAME_BYTES),
    ).fetchone()
    if (
        game is None
        or db.connection.execute(
            "SELECT 1 FROM positions WHERE game_id=? LIMIT 1 OFFSET 1000", (game_id,)
        ).fetchone()
    ):
        raise ValueError("game history exceeds replay bounds")
    if not identities(game):
        raise ValueError("ambiguous players")
    return game


def _linked_id(value):
    # A Lichess player link may append a four-character player token to
    # the eight-character game ID. Neither side nor fragment identifies a game.
    match = re.search(r"lichess[.]org/(?:game/export/)?([a-zA-Z0-9]{6,})", value, re.I)
    if match:
        return match[1][:8]
    match = re.search(r"chess[.]com/(?:game/(?:live|daily)|live/game)/(\d+)", value, re.I)
    return match[1] if match else ""


def _provider(game):
    # Local PGNs can carry the same provider ID as a direct import. Do not
    # choose between conflicting tags or silently accept a repeated tag.
    tags = re.findall(r'(?mi)^\s*\[(GameId|Site|Link|UTCDate|UTCTime)\s+"([^"]*)"', game["pgn"])
    headers = {key.lower(): value.strip() for key, value in tags}
    if len(headers) != len(tags):
        raise ValueError("repeated game metadata")
    values = {headers.get("gameid", "")}
    if game["source"] == "lichess":
        values.add(game["source_id"])
    values.update(_linked_id(headers.get(key, "")) for key in ("site", "link"))
    values.discard("")
    if len(values) > 1:
        raise ValueError("conflicting game identities")
    return {("provider", value) for value in values}


def _history(db, subject, game_id):
    game = bounded_game(db, game_id)
    rows = decisions_for_game(db, game_id, subject)
    if not rows:
        raise ValueError("unavailable replay")
    owner = normalize_identity(subject)
    positions = {key for key, row in rows.items() if row["subject"] == owner}
    if not positions:
        raise ValueError("unowned game")
    first = next(iter(rows.values()))
    replay = identity(
        first["prompt_fen"],
        [row["played_move"] for row in rows.values()],
        game["white"],
        game["black"],
        None,
    )
    keys = {("dated", first["game_key"]), ("replay", replay), ("record", game["source_id"])}
    return keys | _provider(game), positions


def distinct(db, subject, source, checked, check):
    # Include checked duplicates and the boundary in the veto, never in the
    # example denominator. Identical rematches are deliberately inconclusive.
    original, positions = _history(db, subject, source["game_id"])
    if source["position_id"] not in positions:
        raise ValueError("unowned source decision")
    seen = Counter(original)
    candidates = {}
    for game_id in checked:
        check()
        if game_id == source["game_id"]:
            continue
        keys, turns = _history(db, subject, game_id)
        seen.update(keys)
        candidates[game_id] = keys, turns
    return {
        game_id: turns
        for game_id, (keys, turns) in candidates.items()
        if all(seen[key] == 1 for key in keys)
    }
