"""Independently verify an attributed public immediate-mate defense."""

from .back_rank_terminal import terminal
from .opening_public_created_backrank_example import example as checked_example


def _replay(board, root, mate, *, non_backrank=True):
    replay = board.copy(stack=True)
    replay.push(replay.parse_uci(root))
    reply = replay.parse_uci(mate["uci"])
    san = replay.san(reply)
    replay.push(reply)
    if not replay.is_checkmate() or (non_backrank and terminal(replay) is not None):
        raise ValueError("mate witness unavailable")
    return {"root": root, "uci": reply.uci(), "san": san}


def _witness(board, observed):
    anchor = None
    if observed["origin"] == "anchored_preexisting":
        anchor = _replay(
            board,
            observed["anchors"][0]["alternative"]["uci"],
            observed["witness"],
            non_backrank=observed["outcome"] == "avoids",
        )
    if observed["outcome"] == "avoids":
        return anchor
    return _replay(board, observed["played"], observed["witness"])


def example(db, row, binding, source, moves, rows, ply, board, recorded, observed, start, deadline):
    witness = _witness(board, observed)
    value, interrupted = checked_example(
        db,
        row,
        binding,
        source,
        moves,
        rows,
        ply,
        board,
        recorded,
        observed,
        start,
        deadline,
    )
    return {**value, "witness": witness}, interrupted
