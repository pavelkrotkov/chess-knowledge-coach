"""Select fixed, bounded response roles before observing proof outcomes."""

from .back_rank_scan import MAX_MOVES
from .opening_public_forcing_nomination_roles import groups, labels


def _coverage(name, candidates, selected, target, checked):
    unavailable = target is None and (
        name in {"target_move", "guard"} or (name == "block" and not checked)
    )
    return {
        "eligible": None if unavailable else len(candidates),
        "nominated": None if unavailable else len(selected),
        "omitted": None if unavailable else len(candidates) - len(selected),
    }


def select(board, recorded, target, attacks):
    moves = sorted(board.legal_moves, key=lambda move: move.uci())
    if recorded not in moves or len(moves) > MAX_MOVES:
        raise ValueError("legal response selection unavailable")
    selected_groups = groups(board, moves, target, attacks)
    limits = {"target_move": 3, "guard": 2, "capture": 1, "block": 1, "countercheck": 1}
    chosen = {recorded.uci()}
    coverage = {}
    for name, candidates in selected_groups.items():
        others = [uci for uci in candidates if uci != recorded.uci()]
        selected = others[: limits[name]]
        chosen.update(selected)
        coverage[name] = _coverage(name, others, selected, target, board.is_check())
    roles = labels(selected_groups, chosen)
    return [recorded.uci(), *sorted(chosen - {recorded.uci()})], roles, coverage
