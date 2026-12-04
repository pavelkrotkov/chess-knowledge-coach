"""Find candidate guard and interposition geometry without proving it."""

import chess


def guard(board, move, target):
    if target is None or move.from_square == target or target in board.attacks(move.from_square):
        return False
    after = board.copy(stack=True)
    after.push(move)
    return target in after.attacks(move.to_square)


def block(board, move, target, attacks, evasion):
    if evasion and evasion["interposition"]:
        return True
    if target is None or move.from_square == target:
        return False
    for text in attacks:
        attacker = chess.Move.from_uci(text).from_square
        if (
            board.piece_type_at(attacker) in (chess.BISHOP, chess.ROOK, chess.QUEEN)
            and chess.between(attacker, target) & chess.BB_SQUARES[move.to_square]
        ):
            return True
    return False
