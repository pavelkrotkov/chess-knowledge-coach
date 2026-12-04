"""Inventory a small, current set of exact unfamiliar opening contexts."""

from .fact_fingerprint import canonical, digest
from .opening_context_collect import collect
from .opening_context_request_confirm import confirm as confirm
from .opening_context_request_input import SECONDS as SECONDS
from .opening_context_request_input import initialize
from .opening_context_request_state import reuse
from .opening_explore_recent import LIMIT as CENSUS_LIMIT
from .opening_snapshot import GRAPH_SHA256, SOURCE, VERSION
from .opening_unfamiliar_guard import check
from .style_schedule_budget import LIMIT as HISTORY_LIMIT


def inventory(
    db,
    root,
    learner,
    *,
    deadline=None,
    annotation=None,
    budget=None,
    preference=None,
    request_state=None,
):
    inputs = initialize(db, root, learner, budget, deadline, preference)
    if inputs is None:
        return {"status": "unavailable", "reason": "public_reference_unavailable", "contexts": None}
    subject, budget, binding, checksum, dataset = inputs
    shared = reuse(db, root, subject, budget, binding, checksum, request_state, preference)
    census = shared["census"]
    games, coverage, contexts, seen, failed, incomplete, checked, _occurrences = census
    sample_identity = digest(canonical([subject, games, coverage, checked, sorted(seen), failed]))
    identity = {"sample_identity": sample_identity, "reference_index_sha256": checksum}
    sample_inputs = (
        games,
        seen,
        incomplete,
        not failed and not coverage["candidate_recheck_failed"],
        shared,
    )
    result = {
        color: collect(
            db,
            root,
            subject,
            dataset,
            color,
            contexts[color],
            sample_inputs,
            budget,
            binding[1],
            identity,
            annotation,
        )
        for color in ("white", "black")
    }
    check(db, root, subject, binding, budget)
    return {
        "version": "opening-context-inventory-v1",
        "status": "prepared",
        "catalog": {"version": VERSION, "source": SOURCE, "sha256": GRAPH_SHA256},
        "reference_index_sha256": checksum,
        "sample": len(games),
        "sample_identity": sample_identity,
        "preference": preference,
        "decision_binding": digest(
            canonical([subject, sample_identity, checksum, preference, result])
        ),
        "sample_failed": failed,
        "sample_incomplete": incomplete,
        "source_history_work": {
            "used": shared["anchor_source_work"]["used"],
            "limit": HISTORY_LIMIT,
        },
        "coverage": coverage,
        "limits": {
            "seconds": SECONDS,
            "games": CENSUS_LIMIT,
            "owned_anchor_games": CENSUS_LIMIT,
            "owned_anchor_history_steps_per_request": HISTORY_LIMIT,
            "parents_per_color": 2,
            "choices_per_parent": 2,
        },
        "contexts": result,
    }
