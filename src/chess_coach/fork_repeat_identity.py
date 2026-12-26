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


# Restrict provider claims to complete game paths. An unknown endpoint
# could be another spelling of a checked game, even if its first component
# looks like an ID. Match the host without folding the captured game ID.
_HOST = r"(?i:(?:https?://|//)?(?:www[.])?)"
_LICHESS_ID = r"[a-zA-Z0-9]{8}(?:[a-zA-Z0-9]{4})?"
_LICHESS = re.compile(
    _HOST
    + r"(?i:lichess[.]org/(?!analysis(?:[/?#]|$))(?:game/export/|embed/)?)"
    + f"({_LICHESS_ID})"
    + r"(?:/(?:white|black))?/?(?:[?#].*)?"
)
_CHESS_COM = re.compile(
    _HOST + r"(?i:chess[.]com/(?:analysis/)?(?:game/(?:live|daily)|live/game)/)"
    r"([0-9]+)/?(?:[?#].*)?"
)


def _linked_ids(value):
    if match := _LICHESS.fullmatch(value):
        return {("lichess", match[1])}
    if match := _CHESS_COM.fullmatch(value):
        return {("chess.com", match[1])}
    # A plain site label such as "Chess.com" can accompany a valid Link.
    # Only unrecognized paths or extra URL components make it ambiguous.
    if re.search(r"(?:lichess[.]org|chess[.]com)(?:[.:?#]|/.)", value, re.I):
        raise ValueError("ambiguous provider game path")
    # Preserve an opaque game URL literally when the provider is unknown.
    if re.match(r"https?://[^/]+/[^/?#]", value, re.I):
        return {(None, value)}
    if re.fullmatch(rf"{_LICHESS_ID}|[0-9]+", value):
        return {(None, value)}
    return set()


def _chess_ids(claims):
    # Equal digits cannot reconcile two explicit providers. Only a bare
    # duplicate can inherit the meaning of a complete Chess.com ID.
    providers = {provider for provider, _ in claims if provider}
    if len(providers) > 1:
        raise ValueError("conflicting game providers")
    return {value for provider, value in claims if provider == "chess.com"}


def _canonical(claims):
    chess_ids = _chess_ids(claims)
    values = {value for _, value in claims}
    canonical = chess_ids | {
        value[:8] if re.fullmatch(r"[a-zA-Z0-9]{12}", value) else value
        for value in values - chess_ids
    }
    if len(canonical) > 1:
        raise ValueError("conflicting game identities")
    # Retain full tokens too, so an unresolved bare ID still vetoes a replay.
    return values | canonical


def _headers(game):
    # Raw imports can preserve the UTF-8 signature before the first tag.
    pgn = game["pgn"].lstrip("\ufeff")
    tags = re.findall(r'(?mi)^[ \t]*\[(GameId|Site|Link|UTCDate|UTCTime)\s+"([^"]*)"', pgn)
    headers = {key.lower(): value.strip() for key, value in tags}
    if len(headers) != len(tags):
        raise ValueError("repeated game metadata")
    return headers


def _record_ids(source, record):
    # Only the Lichess importer assigns GameId or the Site fallback as
    # source_id. Other channels normally store a digest of the raw PGN.
    if source != "lichess":
        if re.fullmatch("[a-f0-9]{64}", record):
            return set()
        return _linked_ids(record) or {(None, record)}

    # GameId can itself be a URL. Resolve its path before binding the ID,
    # but never let that URL override the provenance of the saved record.
    if not record:
        raise ValueError("empty Lichess record")
    linked = _linked_ids(record) or {(None, record)}
    return linked | {("lichess", value) for _, value in linked}


def _tokens(game, record):
    headers = _headers(game)
    claims = _record_ids(game["source"], record)
    for field in (headers.get("site", ""), headers.get("link", ""), game["site"] or ""):
        claims.update(_linked_ids(field.strip()))
    if token := headers.get("gameid"):
        claims.update(_linked_ids(token) or {(None, token)})
    return claims


def _provider(game):
    record = game["source_id"].strip()
    claims = _tokens(game, record)
    # Named imports identify a channel shared by many games. The import
    # API can also supply the game ID itself here, without a URL or PGN tag.
    source = game["source"].strip()
    if source.casefold() not in {"local", "lichess", "chesscom", "chess.com"}:
        claims.update(_linked_ids(source))
    return {("provider", value) for value in _canonical(claims) | {record}}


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
