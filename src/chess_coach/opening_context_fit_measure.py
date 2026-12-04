"""Read owned projection and compare exact public opportunities."""

import time
from functools import partial

from .opening_context_fit_inputs import _owned
from .opening_context_fit_public import opportunities
from .opening_context_fit_rank import result as compare
from .opening_context_request_state import database
from .opening_fit import _owned_scope
from .style_projection_read import read as projection_read


def _projection(db, root, subject, budget, shared):
    before = database(db)
    captured = []
    value = projection_read(
        root,
        subject,
        database=db.path,
        deadline=min(budget.expires, time.monotonic() + 12),
        observe=captured.append,
    )
    after = database(db)
    if before != after:
        raise ValueError("owned projection source changed")
    if captured:
        shared["finite_checks"].append(partial(captured[0].check, budget.check))
    elif value is not None:
        raise ValueError("owned projection capture unavailable")
    else:
        shared["finite_unavailable"] = True
    return value


def _measure(db, root, subject, color, path, admitted, budget):
    shared = budget._context816
    if "projection" not in shared:
        shared["projection"] = _projection(db, root, subject, budget, shared)
    projection = shared["projection"]
    if projection is None:
        return {"reason": "owned_projection_unavailable"}
    with _owned_scope(db, budget):
        owned = _owned(db, subject, path[0] if color == "black" else None, projection["profile"])
    cohort = owned.get("colors", {}).get(color, {})
    if not cohort.get("positive"):
        return {"reason": "own_cohort_unqualified", "owned": cohort}
    control = cohort["time_control"]
    public, source = opportunities(root, subject, color, path, admitted, control, budget)
    return {
        **compare(admitted, public),
        "owned": cohort,
        "control": control,
        "public": public,
        "opportunity_index": source,
    }
