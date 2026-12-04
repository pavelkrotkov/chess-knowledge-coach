"""Check common history and measurement scope for a preparation comparison."""


def _ready(history):
    return (
        isinstance(history, dict)
        and history.get("status") == "checked"
        and bool(history.get("checked_games"))
    )


def histories(left, right):
    first = left.get("preparation", {}).get("history")
    second = right.get("preparation", {}).get("history")
    if not _ready(first) or not _ready(second):
        return None
    if any(
        first.get(key) is None or first.get(key) != second.get(key)
        for key in ("sample_binding", "time_projection", "limits")
    ):
        return None
    return first, second


def _target(row):
    result = row.get("development", {})
    indices = result.get("selected_indices", [])
    if len(indices) != 1 or type(indices[0]) is not int or indices[0] < 0:
        return None
    try:
        value = result["targets"][indices[0]]
        return tuple(
            value.get(key) for key in ("skill", "operation", "origin", "subtype", "priority")
        )
    except (IndexError, KeyError, TypeError):
        return None


def same_target(left, right):
    value = _target(left)
    return value is not None and value == _target(right)
