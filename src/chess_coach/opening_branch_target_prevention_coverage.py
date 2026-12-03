"""Assess the selected fork-prevention origin coverage."""


def prevention(part, target):
    subtype = target.get("subtype") or ""
    origin = subtype.removeprefix("knight_fork_")
    chosen = part.get("origins", {}).get(origin, {})
    selected = part.get("selected")
    if type(selected) is not int or selected <= 0:
        return False
    counts = (chosen.get("unsupported"), chosen.get("incomplete"), part.get("censored"))
    conditions = (
        chosen.get("analyzed") == selected,
        all(type(count) is int and count == 0 for count in counts),
        part.get("status") == "prepared",
        part.get("more_eligible") is False,
        part.get("unknown_context") == 0,
        part.get("interrupted") is False,
        part.get("proof_limit") is False,
    )
    return all(conditions)
