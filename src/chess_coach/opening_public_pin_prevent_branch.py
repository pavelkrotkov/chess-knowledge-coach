"""Select and merge per-origin public pin-prevention coverage."""

from .opening_public_mate_coverage import coverage, finish, unavailable
from .opening_public_pin_prevent_coverage import collect
from .opening_public_proof_coverage import _selected
from .opening_public_proof_source import MAX_GAMES


def branch(db, binding, move, deadline, *, origin, start, budget, check, charge):
    if binding["control"] == "unknown":
        return unavailable("nominal_context_unknown")
    found = _selected(db, binding, move, deadline)
    if found is None:
        return unavailable("deadline")
    rows, context = found
    selected = rows[:MAX_GAMES]
    budget["branch"] = 0
    result = coverage(context, selected, len(rows) > MAX_GAMES, binding, kind="pin_prevention")
    result.update(
        positions_inspected=0, positions_unvisited=0, roots_nominated=0, proof_limit=False
    )
    collect(db, selected, binding, move, origin, start, deadline, check, charge, result)
    result["branch_proofs"] = budget["branch"]
    return finish(result)


def combined(existing, created, total):
    result = {}
    for label in ("played", "alternative"):
        first, second = existing[label], created[label]
        ready = first["status"] == second["status"] == "prepared"
        result[label] = {
            "status": "prepared" if ready else "incomplete",
            "eligible": first.get("eligible"),
            "selected": first.get("selected"),
            "origins": {"existing": first, "created": second},
            "created_pin_proofs": total,
        }
    return result
