"""Read competing provenance from already owner-checked fork games only."""

from dataclasses import dataclass

from .fork_import_headers import HEADER_LIMIT, headers, token
from .learner_identity import normalize_identity


def _provider(row, ids):
    if row["source"] == "lichess":
        ids.add(token(row["source_id"]))
    if len(ids) > 1:
        raise ValueError("competing game IDs")
    return next(iter(ids), None)


@dataclass(frozen=True)
class Origin:
    provider: str | None
    replay: tuple
    synced: bool
    local_record: tuple | None


def _local_record(tags, provider, replay):
    # A finished local score with matching play, players and non-UTC tags
    # cannot independently corroborate itself. Do not equate unfinished
    # fragments or different events on the strength of a shared line.
    if provider or tags.get("Result") not in {"1-0", "0-1", "1/2-1/2"}:
        return None
    metadata = tuple(
        sorted((k, v) for k, v in tags.items() if k not in {"UTCDate", "UTCTime", "White", "Black"})
    )
    return replay, metadata


def read(db, game_id):
    # Bound both the metadata read and the move list by the replay budget.
    # SQLite text substr stops at NUL. A short prefix is complete only
    # at EOF. Probe one byte after its encoded length in the same row,
    # keeping the header limit in characters even for multibyte text.
    row = db.connection.execute(
        """SELECT source, source_id, site, white, black, raw,
                  CASE WHEN length(raw) < :size THEN
                      length(substr(CAST(pgn AS BLOB), length(CAST(raw AS BLOB)) + 1, 1))
                  ELSE 0 END AS incomplete
           FROM (SELECT source, source_id, site, white, black, pgn, substr(pgn,1,:size) AS raw
                 FROM games WHERE id=:game)""",
        {"size": HEADER_LIMIT + 1, "game": game_id},
    ).fetchone()
    if row["incomplete"]:
        raise ValueError("incomplete game prefix")
    tags, ids = headers(row["raw"])
    provider = _provider(row, ids)
    if tags.get("Site") != row["site"]:
        raise ValueError("site differs")
    players = tuple(normalize_identity(row[name]) for name in ("white", "black"))
    if None in players:
        raise ValueError("unknown player")
    moves = db.connection.execute(
        "SELECT uci FROM positions WHERE game_id=? ORDER BY ply LIMIT 1001", (game_id,)
    ).fetchall()
    if not 1 <= len(moves) <= 1000:
        raise ValueError("move list unavailable")
    replay = (
        players,
        " ".join(tags.board().fen(en_passant="fen").split()[:4]),
        tuple(move[0] for move in moves),
    )
    return Origin(
        provider, replay, row["source"] == "lichess", _local_record(tags, provider, replay)
    )
