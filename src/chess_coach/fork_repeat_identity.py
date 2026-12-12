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


def _linked_ids(value):
    # Preserve the literal token too. A provider ID can arrive as a URL
    # even in GameId, or as a bare token in Site or Link.
    links = re.findall(r"(?i:lichess[.]org/(?:game/export/)?)([a-zA-Z0-9]{6,})", value)
    links += re.findall(
        r"(?i:chess[.]com/(?:analysis/)?(?:game/(?:live|daily)|live/game)/)([0-9]+)", value
    )
    if links:
        return set(links)
    # Preserve an opaque game URL literally when the provider is unknown.
    if re.match(r"https?://[^/]+/[^/?#]", value, re.I):
        return {value}
    if re.fullmatch(r"[a-zA-Z0-9]{8}(?:[a-zA-Z0-9]{4})?|[0-9]+", value):
        return {value}
    return set()


def _canonical(value):
    # Lichess player links add four characters to the case-sensitive game ID.
    if re.fullmatch(r"[a-zA-Z0-9]{12}", value):
        return value[:8]
    return value


def _headers(game):
    tags = re.findall(r'(?mi)^[ \t]*\[(GameId|Site|Link|UTCDate|UTCTime)\s+"([^"]*)"', game["pgn"])
    headers = {key.lower(): value.strip() for key, value in tags}
    if len(headers) != len(tags):
        raise ValueError("repeated game metadata")
    return headers


def _tokens(game, record):
    headers = _headers(game)
    values = set()
    for field in (headers.get("site", ""), headers.get("link", ""), game["site"] or ""):
        values.update(_linked_ids(field.strip()))
    # Non-provider imports normally use the raw PGN digest as their record ID.
    if game["source"] == "lichess" or not re.fullmatch("[a-f0-9]{64}", record):
        values.update(_linked_ids(record) or {record})
    if token := headers.get("gameid"):
        values.update(_linked_ids(token) or {token})
    return values


def _provider(game):
    record = game["source_id"].strip()
    values = _tokens(game, record)
    if "/" in game["source"]:
        values.update(_linked_ids(game["source"]))
    canonical = {_canonical(value) for value in values}
    if len(canonical) > 1:
        raise ValueError("conflicting game identities")
    return {("provider", value) for value in values | canonical | {record}}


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
    keys = {("dated", first["game_key"]), ("replay", replay)}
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
