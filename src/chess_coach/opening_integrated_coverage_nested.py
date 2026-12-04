"""Preserve bounded origin and fork subcoverage without proof bodies."""

from .opening_integrated_coverage_units import units


def nested(value, scalar, kind):
    result = {}
    for name in ("origins", "limit_games", "forks"):
        item = value.get(name)
        if not isinstance(item, dict):
            continue
        result[name] = _part(name, item, scalar, kind)
    return result


def _part(name, item, scalar, kind):
    if name == "forks":
        value = scalar(item)
        return {
            **value,
            "units": units(value, "fork"),
            "example_available": bool(item.get("example")),
        }
    if name == "limit_games":
        return {key: val for key, val in item.items() if isinstance(val, int)}
    return {
        key: {
            **scalar(val),
            "units": units(scalar(val), kind),
            "example_available": bool(val.get("example")),
        }
        for key, val in item.items()
        if isinstance(val, dict)
    }
