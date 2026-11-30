"""Explain and group the owned back-rank defense course roles."""

import chess

from .back_rank_evidence import load
from .course_pgn import chapter


def explanation(db, subject, owned):
    snapshot = owned["source_snapshot"]
    evidence, fact, _ = load(db, owned["source"]["evidence_id"], subject)
    defense = fact["payload"]["defense"]
    played = next(
        item for item in defense["alternatives"] if item["move"]["uci"] == defense["played"]
    )
    mate = played["back_rank"][0]["move"]["san"]
    board = chess.Board(snapshot["prompt_fen"])
    alternative = board.san(board.parse_uci(snapshot["lines"][0]))
    origin = {
        "newly_allowed": "Your recorded move allowed a new back-rank mate",
        "anchored_preexisting": "Your recorded move left a back-rank mate available",
    }[defense["origin"]]
    review = evidence["review_status"]
    color = snapshot["learner_color"].capitalize()
    played_san = played["move"]["san"]
    note = f"Provisional recurring observation. Source review: {review}."
    text = (
        f"{color} to move. {origin}: "
        f"after {played_san}, the opponent can play {mate}. "
        f"The checked alternative {alternative} avoids immediate mate in the replies checked; "
        f"it does not establish overall safety. {note}"
    )
    return {
        **chapter(
            "Understand the back-rank threat", note, snapshot, owned["source"], guidance=text
        ),
        "role": "explanation",
    }


def compose(db, subject, owned, practice, budget):
    with budget.scope(snapshot=False):
        result = [explanation(db, subject, owned), {**owned, "role": "worked"}]
    if practice is not None:
        result.append({**practice, "role": "practice"})
    return result
