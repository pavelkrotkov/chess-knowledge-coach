"""Find deterministic real attacker, quiet-anchor and checking-root bindings."""

import chess

from .fork_defense_history import quiet_after
from .opening_public_skewer_prevention_checks import checks


def captures(board, recorded, budget):
    moves = sorted(board.legal_moves, key=lambda move: (move != recorded, move.uci()))
    for move in moves:
        budget.probe()
        piece = board.piece_at(move.to_square)
        if (
            board.is_capture(move)
            and not board.is_en_passant(move)
            and piece is not None
            and piece.piece_type in (chess.ROOK, chess.BISHOP, chess.QUEEN)
        ):
            yield move, piece


def threats(board, defense, budget):
    for anchor in sorted(board.legal_moves, key=lambda move: move.uci()):
        budget.probe()
        if anchor == defense or board.is_castling(anchor):
            continue
        after = quiet_after(board, anchor)
        if after is None or after.is_game_over(claim_draw=True):
            continue
        yield from checks(board, after, defense, anchor, budget)
