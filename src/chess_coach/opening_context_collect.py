"""Collect one color's checked context candidates and requested annotations."""

from .opening_context_history import ordered
from .opening_context_parent import parent
from .opening_distance_history import history


def collect(
    db, root, subject, dataset, color, contexts, sample, budget, index, identity, annotation
):
    _, _, _, _, shared = sample
    selected, omitted, tied = ordered(contexts)
    checked_history = (
        history(db, subject, color, budget, selected=shared["preparation_selection"])
        if selected and annotation is None and shared["preparation_selection"] is not None
        else None
    )
    history_state = [annotation is None, checked_history]
    owned_development = {}
    parents = [
        parent(
            db,
            root,
            subject,
            dataset,
            color,
            key,
            path,
            count,
            sample,
            budget,
            index,
            identity,
            annotation,
            history_state,
            owned_development,
        )
        for (key, path), count in selected
    ]
    return {
        "parents": parents,
        "omitted": omitted,
        "truncated": bool(omitted),
        "boundary_tie": tied,
    }
