"""Identify the same verified game across independent import routes."""

from .db import Database
from .fact_fingerprint import canonical, digest
from .learner_identity import normalize_identity


def identity(initial_position, moves, white, black, observation_at):
    """Hash the existing mastery game identity payload without changing its schema."""
    return digest(
        canonical(
            {
                "initial_position": initial_position,
                "moves": moves,
                "white": normalize_identity(white),
                "black": normalize_identity(black),
                "observation_at": observation_at,
            }
        )
    )


def game_identity(db: Database, game_id: int, decisions: list[dict]) -> str:
    game = db.connection.execute(
        "SELECT white, black FROM games WHERE id = ?", (game_id,)
    ).fetchone()
    first = decisions[0]
    return identity(
        first["prompt_fen"],
        [item["played_move"] for item in decisions],
        game["white"],
        game["black"],
        first["observation_at"],
    )
