"""Count proved and unresolved supported forks without inferring mistakes."""

from .fork_game_trend_validate import OUTCOMES

EXAMPLE_LIMIT = 20


def empty(eligible):
    return {
        "eligible": eligible,
        **dict.fromkeys(OUTCOMES, 0),
        "unresolved_roots": 0,
        "examples": [],
        "_other_examples": [],
    }


def add(counts, position, outcome, reason):
    counts[outcome] += 1
    if reason == "unresolved_roots":
        counts["unresolved_roots"] += 1
    if outcome == "no_candidate":
        return
    key = "examples" if outcome in {"played", "awaiting"} else "_other_examples"
    if len(counts[key]) < EXAMPLE_LIMIT:
        counts[key].append({"position_id": position, "outcome": outcome})


def finish(counts):
    counts["examples"] = (counts["examples"] + counts.pop("_other_examples"))[:EXAMPLE_LIMIT]
    counts["scanned"] = sum(counts[key] for key in OUTCOMES)
    counts["unchecked"] = counts["eligible"] - counts["scanned"]
    counts["opportunities"] = counts["played"] + counts["awaiting"]
    return counts


def fully_checked(turn):
    # A completed scan can still have unresolved or truncated root evidence.
    roots = turn["roots"]
    if turn["reason"] is not None or turn["unsearched"] != 0:
        return False
    if not len(roots) == turn["attempted"] == turn["total"]:
        return False
    return _resolved(turn, roots)


def _resolved(turn, roots):
    if any(state not in {"outside", "proved"} for _, _, state in roots):
        return False
    proved = {move for move, _, state in roots if state == "proved"}
    if not proved:
        return turn["outcome"] == "no_candidate"
    return turn["outcome"] == ("played" if turn["played"] in proved else "awaiting")


def sample(games):
    result = empty(sum(item["eligible"] for item in games))
    result["games"] = len(games)
    result["newest"] = games[0]["date"] if games else None
    result["oldest"] = games[-1]["date"] if games else None
    result["fully_checked"] = 0
    for game in games:
        turns = (game.get("root_details") or {}).get("turns", ())
        result["fully_checked"] += sum(map(fully_checked, turns))
        for position, outcome, reason in game["results"]:
            add(result, position, outcome, reason)
    return finish(result)
