"""Complete one named capture with bounded exchange and counterplay checks."""

from .material_exchange import exchange
from .material_lines import material
from .material_reply_guard import MIN_GAIN
from .objective_protection_other import reason as counterplay_reason


def consequence(board, reply, reply_san, capture, target, color, initial, check, budget, detail):
    trace = []
    gain = exchange(board, capture, budget=budget, check=check, trace=trace if detail else None)
    net = None if gain is None else material(board, color) - initial + gain
    if net is None or net < MIN_GAIN:
        return None
    capture_san = board.san(capture)
    board.push(capture)
    alternatives = list(board.legal_moves)
    if counterplay_reason(board, alternatives, target, check=check):
        return None
    if check is not None:
        check()
    return (
        reply.uci(),
        reply_san,
        capture.uci(),
        capture_san,
        net,
        tuple(trace),
        _moves(alternatives, detail),
    )


def _moves(alternatives, detail):
    if not detail:
        return ()
    return tuple(sorted(move.uci() for move in alternatives))
