"""Pick a checked, independently dated game turn without deriving a rate."""

from .fork_repeat_grade import instant
from .fork_repeat_identity import distinct


def _opportunity(turn):
    proved = {root["move"] for root in turn["roots"] if root["state"] == "proved"}
    if not proved or turn["unsearched"] != 0 or len(turn["roots"]) != turn["total"]:
        return False
    return turn["outcome"] == ("played" if turn["played"] in proved else "awaiting")


def _opportunities(game, positions):
    # Require complete detail for the displayed game's denominator, even
    # though a single checked game can never qualify two comparison windows.
    turns = game["turns"]
    if (
        not positions
        or game["eligible"] != len(turns)
        or positions != {t["position_id"] for t in turns}
    ):
        return None
    opportunities = [turn for turn in turns if turn["outcome"] in {"played", "awaiting"}]
    if not all(map(_opportunity, opportunities)):
        return None
    return opportunities


def _example(game, positions, answer, cutoff, comparison):
    opportunities = _opportunities(game, positions)
    if not opportunities:
        return None
    turn = opportunities[0]
    start = instant(turn["date"])
    if not answer < start <= cutoff:
        return None
    position = turn["position_id"]
    status = "played" if turn["outcome"] == "played" else "pending"
    if comparison and status != "played":
        status = comparison["decisions"].get(position, "pending")
    return {
        "position": position,
        "game": game["game_id"],
        "start": start,
        "status": status,
        "opportunities": len(opportunities),
        "eligible": game["eligible"],
    }


def _current(games):
    return (
        games
        and not games["historical"]
        and games["selection_complete"]
        and not games["coverage"]["candidate_recheck_failed"]
        and not games["coverage"]["boundary_tie"]
    )


def later(db, subject, repeat, games, cutoff, check):
    if not _current(games):
        return None
    answer = repeat["grades"][1]["answer"]
    # Avoid replaying the frontier when even its latest game is too early.
    if not games["newer"]["newest"] or instant(games["newer"]["newest"]) <= answer:
        return None
    candidates = distinct(db, subject, repeat["source"], games["checked_ids"], check)
    for name in ("newer", "earlier"):
        comparison = (games["comparison"] or {}).get(name)
        for game in games[name]["root_game_coverage"]:
            check()
            example = _example(game, candidates.get(game["game_id"]), answer, cutoff, comparison)
            if example:
                return example
    return None
