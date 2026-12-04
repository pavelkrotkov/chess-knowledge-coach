"""Return checked roots, preserving certificates when later work expires."""

from .back_rank_scan import MAX_MOVES
from .opening_public_discovery_mate_root import qualify
from .opening_public_mate_policy import check


def inspect(board, recorded, start, deadline):
    answers = []
    roots = sorted(board.legal_moves, key=lambda move: move.uci())
    if len(roots) > MAX_MOVES:
        return answers, 0, len(roots), True
    checked = 0
    try:
        check(deadline)
        for move in roots:
            check(deadline)
            value = qualify(board, move, recorded, start, deadline)
            check(deadline)
            checked += 1
            if value is not None:
                answers.append(value)
        check(deadline)
    except TimeoutError:
        return answers, checked, len(roots) - checked, True
    return answers, checked, 0, False
