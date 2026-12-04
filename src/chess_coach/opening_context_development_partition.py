"""Partition exact candidate target evidence without inventing missing comparisons."""

from .opening_context_fork_targets import _fork_targets
from .opening_revision_priority import choose


def partition(items, eligibility, candidates, color, owned):
    result = {
        "eligible": [],
        "proved": [],
        "rejected": [],
        "unknown": [],
        "witnesses": {},
        "tied": [],
        "provisional": [],
        "candidates": {},
    }
    for item in items:
        move = item["uci"]
        state = eligibility[move]
        if state == "materially_worse":
            result["rejected"].append(move)
        elif state != "admitted":
            result["unknown"].append({"move": move, "reason": state})
        else:
            targets = [*candidates.get(move, []), *_fork_targets(item, color, owned)]
            value = choose(targets)
            result["candidates"][move] = value
            if value["status"] in {"supported", "provisional"}:
                result["proved"].append(move)
                result["witnesses"][move] = value["targets"][value["selected_indices"][0]][
                    "material"
                ]
            else:
                result["unknown"].append({"move": move, "reason": "target_evidence_unavailable"})
    return result
