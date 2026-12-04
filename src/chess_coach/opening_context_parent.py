"""Collect one parent and bind the exact sources that it uses."""

from functools import partial

from .opening_context_annotations import annotate
from .opening_context_candidates import choices
from .opening_context_choice import token
from .opening_context_fork_read import enrich as public_fork
from .opening_context_owned_measure import enrich as owned_comparison
from .opening_context_request_confirm import _confirm_snapshot, _confirm_sources, _source_snapshot
from .opening_distance_history import history
from .opening_distance_inventory import enrich
from .opening_public_comparison_read import enrich as comparison
from .tactical_study_path import planning


def requested(items, annotation):
    if annotation is False:
        return []
    if annotation in (None, ""):
        return items
    return [item for item in items if token(item["selection"]) == annotation]


def parent(
    db,
    root,
    subject,
    dataset,
    color,
    parent_key,
    path,
    count,
    sample,
    budget,
    index,
    identity,
    annotation,
    history_state,
    owned_development,
):
    games, seen, incomplete, history_verified, shared = sample
    found = choices(
        db, root, subject, dataset, color, parent_key, path, seen, incomplete, budget, index
    )
    for item in found["items"]:
        item["selection"].update(identity)
    items = requested(found["items"], annotation)
    if items:
        watched = _source_snapshot(root, subject, items)
        shared["confirmations"].append(
            partial(_confirm_sources, root, subject, items, watched, budget)
        )
        directory, _ = planning(root, subject)
        shared["finite_checks"].append(partial(_confirm_snapshot, directory, watched, budget))
        if not history_state[0]:
            history_state[1] = (
                history(db, subject, color, budget, selected=shared["preparation_selection"])
                if shared["preparation_selection"] is not None
                else None
            )
            history_state[0] = True
        enrich(items, history_state[1], budget, index)
        owned_comparison(db, root, subject, games, color, parent_key, path, items, budget)
        comparison(root, subject, items, index, budget)
        public_fork(root, subject, items)
    group = {"parent": parent_key, "path": list(path), "occurrences": count, **found}
    return annotate(
        group,
        db,
        root,
        subject,
        color,
        path,
        items,
        games,
        budget,
        history_verified,
        incomplete,
        annotation,
        owned_development,
    )
