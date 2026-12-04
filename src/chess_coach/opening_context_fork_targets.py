"""Bind scoped owned targets to an actual checked public fork witness."""

from .opening_context_development_public import witness


def _fork_target(target, material, incomplete):
    if (target["skill"], target["operation"]) != ("fork", "execute"):
        return None
    if target["status"] not in {"reviewed", "provisional"} or target["miss_games"] < 2:
        return None
    status = "supported" if target["status"] == "reviewed" and not incomplete else "provisional"
    return {
        "skill": target["skill"],
        "operation": target["operation"],
        "origin": target["origin"],
        "subtype": target["subtype"],
        "priority": target["priority"],
        "review": target["status"],
        "miss_games": target["miss_games"],
        "status": status,
        "public": {
            "status": "matched" if status == "supported" else "provisional_match",
            "authority": "opening-context-public-fork-v1",
        },
        "material": {"kind": "fork", **material},
    }


def _fork_targets(item, color, owned):
    try:
        material = witness(item, color)
    except (ValueError, TypeError, KeyError, IndexError):
        return []
    if material is None:
        return []
    return [
        value
        for target in owned["targets"]
        if (value := _fork_target(target, material, owned["incomplete"])) is not None
    ]
