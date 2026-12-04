"""Conservative capture of the exact named attacker."""

import chess

from .material_exchange_rules import has_legal_recapture, ordinary_capture
from .objective_protection_other import reason as counterplay


def capture(board, request, attacker, check):
    move = board.parse_uci(request.defense)
    if move not in board.legal_moves:
        return "refused", "illegal_move", None
    if move == chess.Move.from_uci(request.anchor):
        return "refused", "same_as_anchor", None
    if move.to_square != attacker or not board.is_capture(move):
        return "refused", "not_named_capture", None
    if not ordinary_capture(board, move):
        return "ambiguous", "unsupported_capture", None
    check()
    if has_legal_recapture(board, move, check=check):
        return "ambiguous", "recapture", None
    after = board.copy()
    san = board.san(move)
    after.push(move)
    if counterplay(after, list(after.legal_moves), attacker, check=check):
        return "ambiguous", "counterplay", None
    check()
    return "supported", "named_attacker_removed", san
