"""Recheck the legal same-target guard witness on both original histories."""

import chess


def replay(board, move, target, witness):
    attack = chess.Move.from_uci(witness["capture"])
    reply = chess.Move.from_uci(witness["recapture"])
    _before(board, move, target, attack)
    _after(board, move, target, attack, reply, witness)


def _before(board, move, target, attack):
    old = board.copy(stack=False)
    old.turn = not old.turn
    if attack not in old.legal_moves or attack.to_square != target:
        raise ValueError("guard attack unavailable")
    old.push(attack)
    if chess.Move(move.from_square, target) in old.legal_moves:
        raise ValueError("guard was not newly added")


def _after(board, move, target, attack, reply, witness):
    after = board.copy(stack=True)
    after.push(move)
    if attack not in after.legal_moves:
        raise ValueError("guard attack changed")
    after.push(attack)
    if reply not in after.legal_moves or not after.is_capture(reply):
        raise ValueError("guard recapture unavailable")
    if reply.from_square != move.to_square or reply.to_square != target:
        raise ValueError("guard recapture changed")
    if witness["opponent_gain_max"] > 0:
        raise ValueError("guard exchange unavailable")
