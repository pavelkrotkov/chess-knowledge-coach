"""Project only typed finite fields from a checked example, never proof trees."""

from .opening_integrated_example_fields import LISTS, NESTED, scalars


def _list(values, depth):
    if values is None:
        return None
    if not isinstance(values, list):
        return None
    return [
        item(value, depth + 1)
        if isinstance(value, dict)
        else (value if isinstance(value, (str, int, float, bool)) or value is None else None)
        for value in values
    ]


def item(value, depth):
    result = scalars(value)
    if depth >= 5:
        return result
    for name in NESTED:
        child = value.get(name)
        if isinstance(child, dict):
            result[name] = item(child, depth + 1)
    for name in LISTS:
        if name in value:
            result[name] = _list(value[name], depth)
    return result
