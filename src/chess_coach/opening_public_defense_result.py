"""Classify exact legal mating witnesses without claiming general safety."""

from .back_rank_proposal import anchors


def _outcome(result, outcome, origin, witness, anchors):
    return dict(
        result,
        status="opportunity",
        outcome=outcome,
        origin=origin,
        witness=witness,
        anchors=anchors,
    )


def _allowed(result, played, candidates, witnesses, safe):
    if not safe:
        return None
    for mate in played["other_mates"]:
        matching = [item for item in witnesses if item["mate"]["uci"] == mate["uci"]]
        if mate["uci"] not in candidates or matching:
            origin = "anchored_preexisting" if matching else "newly_allowed"
            return _outcome(result, "allows", origin, mate, matching)
    return None


def classify(result, candidates):
    """Classify only after every legal alternative has a complete scan."""
    items = result["alternatives"]
    played = next(item for item in items if item["move"]["uci"] == result["played"])
    witnesses = anchors(items, candidates, result["played"])
    safe = [item for item in items if item["back_rank"] == item["other_mates"] == []]
    allowed = _allowed(result, played, candidates, witnesses, safe)
    if allowed is not None:
        return allowed
    return _avoided(result, played, safe, witnesses)


def _avoided(result, played, safe, witnesses):
    non_backrank = [item for item in witnesses if not item["back_rank"]]
    if played in safe and non_backrank:
        return _outcome(
            result, "avoids", "anchored_preexisting", non_backrank[0]["mate"], non_backrank
        )
    return {**result, "status": "unknown", "reason": "no_qualified_comparison"}
