"""Describe recorded outcomes without treating decisions as independent games."""

from collections import Counter, defaultdict


def _eligible(item, name):
    allowed = item.get("eligible_dimensions")
    return allowed is None or name in allowed


def _outcome(value):
    return value if value in {"win", "draw", "loss"} else "unknown"


def outcomes(observations, dimensions):
    result = {}
    for name in dimensions:
        groups = defaultdict(dict)
        for item in observations:
            if not _eligible(item, name):
                continue
            choice = item["choices"].get(name)
            if choice in (None, "ambiguous"):
                continue
            game = item["game_id"]
            outcome = _outcome(item.get("game_outcome"))
            previous = groups[choice].get(game, outcome)
            groups[choice][game] = outcome if previous == outcome else "unknown"
        result[name] = {
            choice: {"games": len(games), "outcomes": dict(Counter(games.values()))}
            for choice, games in groups.items()
        }
    return result
