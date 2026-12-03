"""Nominate positional candidates without treating a turn change as a move."""

from .back_rank_scan import mate_scan


def proposal(board, budget, *, kind="back_rank"):
    if board.is_check() or board.ep_square is not None or board.is_repetition(2):
        return None
    probe = board.copy(stack=False)
    probe.turn = not probe.turn
    if not probe.is_valid() or probe.is_check():
        return None
    result = mate_scan(probe, budget)
    if result["status"] != "complete":
        return None
    return _moves(result, kind)


def _moves(result, kind):
    keys = {
        "all": ("back_rank", "other_mates"),
        "back_rank": ("back_rank",),
        "other_mates": ("other_mates",),
    }
    return {_uci(item) for key in keys[kind] for item in result[key]}


def _uci(item):
    return item["move"]["uci"] if "move" in item else item["uci"]


def anchors(items, candidates, played):
    return [
        {
            "alternative": item["move"],
            "mate": mate.get("move", mate),
            "back_rank": kind == "back_rank",
        }
        for item in items
        if item["quiet"] and item["move"]["uci"] != played
        for kind in ("back_rank", "other_mates")
        for mate in item[kind]
        if _uci(mate) in candidates
    ]
