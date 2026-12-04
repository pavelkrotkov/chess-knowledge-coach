"""Nominate exact checking sliders and rear pieces on a quiet anchor."""

import chess

from .skewer_game_geometry import rear


def checks(board, after, defense, anchor, budget):
    for move in sorted(after.legal_moves, key=lambda item: item.uci()):
        budget.probe()
        if move.from_square != defense.to_square or not after.gives_check(move):
            continue
        geometry = rear(after, move)
        if geometry is None:
            continue
        target, piece = geometry[1]
        if piece.color == board.turn and piece.piece_type != chess.KING:
            yield anchor, move, target, piece
