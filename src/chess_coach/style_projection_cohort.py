"""Bind the exact bounded candidate membership and game-context source rows."""

from .learner_identity import normalize_identity
from .style_projection_budget import Unavailable
from .style_time_projection import VERSION

GAME_FIELDS = (
    "id,source,source_id,pgn,event,site,date,round,white,black,result,time_control,"
    "white_elo,black_elo,variant,termination,created_at"
)
POSITION_FIELDS = "id,game_id,ply,fen,san,uci,clock_seconds"


def _candidates(source, subject, side):
    return source.query(
        "candidate:" + side,
        f"""SELECT game_id,started_at FROM style_game_times
        WHERE status=? AND version=? AND {side}_identity=?
        ORDER BY started_at DESC,game_id DESC LIMIT 11""",
        ("current", VERSION, subject),
    )


def _uncertain(source, subject):
    for side in ("white", "black"):
        source.query(
            "unknown-time:" + side,
            f"""SELECT 1 FROM style_game_times WHERE status='unknown_time'
            AND version=? AND {side}_identity=? LIMIT 11""",
            (VERSION, subject),
        )
    source.query(
        "unknown-owner",
        "SELECT 1 FROM style_game_times WHERE status IN ('stale','unknown_identity') LIMIT 11",
    )
    for status in ("current", "unknown_time"):
        for op in ("<", ">"):
            source.query(
                "version:" + status + op,
                f"SELECT 1 FROM style_game_times WHERE status=? AND version {op} ? LIMIT 11",
                (status, VERSION),
            )


def cohort(source, learner):
    subject = normalize_identity(learner)
    if subject is None:
        raise Unavailable("subject unavailable")
    rows = _candidates(source, subject, "white") + _candidates(source, subject, "black")
    rows.sort(key=lambda item: (item[1], item[0]), reverse=True)
    _uncertain(source, subject)
    game_ids = []
    for game_id, _ in rows[:10]:
        source.query(
            "game",
            f"""SELECT {GAME_FIELDS},t.started_at,t.white_identity,t.black_identity
            FROM games g JOIN style_game_times t ON t.game_id=g.id
            WHERE g.id=? AND t.status='current' AND t.version=?""",
            (game_id, VERSION),
        )
        positions = source.query(
            "positions",
            f"SELECT {POSITION_FIELDS} FROM positions WHERE game_id=? ORDER BY ply LIMIT 1001",
            (game_id,),
        )
        if len(positions) > 1000:
            raise Unavailable("game position limit")
        game_ids.append(game_id)
    return game_ids
