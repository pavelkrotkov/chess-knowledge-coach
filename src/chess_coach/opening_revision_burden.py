"""Compare only commensurate checked-history preparation costs."""

from .opening_revision_burden_scope import histories, same_target


def _measure(histories):
    first, second = (value.get("branches", {}).get("alternative", {}) for value in histories)
    if first.get("plies") is None or first["plies"] != second.get("plies"):
        return None
    values = first.get("not_seen_edges"), second.get("not_seen_edges")
    if any(type(value) is not int for value in values) or values[0] == values[1]:
        return None
    return values


def burden(left, right, preference):
    if (
        preference != "lower_not_seen_edges"
        or not same_experiment(left, right)
        or not same_target(left, right)
    ):
        return None
    history = histories(left, right)
    values = _measure(history) if history else None
    if values is None:
        return None
    return left["choice"]["uci"] if values[0] < values[1] else right["choice"]["uci"]


def same_experiment(left, right):
    a, b = left["admission"], right["admission"]
    return (
        type(a.get("depth")) is int
        and a["depth"] == b.get("depth")
        and a.get("policy") == b.get("policy")
    )
