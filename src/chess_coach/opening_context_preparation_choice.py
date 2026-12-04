"""Choose lower preparation only under a fully commensurate scope."""

from .opening_context_preparation_scope import comparison, history


def _choice(items, move):
    return next(item for item in items if item["uci"] == move)


def _totals(values):
    totals = []
    for value in values:
        first = value["counts"]["new_edges"]
        second = value["counts"]["revised_edges"]
        if type(first) is not int or type(second) is not int:
            return None
        totals.append(first + second)
    return totals


def burden(items, moves):
    choices = [_choice(items, move) for move in moves]
    comparisons = [item["comparison"] for item in choices]
    if not comparison(*comparisons):
        return None
    values = [item["distance"] for item in choices]
    if not history(*values):
        return None
    totals = _totals(values)
    if totals is None or totals[0] == totals[1]:
        return None
    return moves[totals.index(min(totals))]
