"""Bind checked family demand to its worked source and coverage."""

from .opening_branch_target_coverage import complete as _complete
from .opening_branch_target_match import matches
from .opening_branch_target_reference import reference


def associate(session, target, raw, label, incomplete):
    hits = _hits(session, target, raw, label)
    qualified = bool(hits) and target["status"] in {"reviewed", "provisional"}
    complete = not incomplete and qualified and all(item["coverage_complete"] for item in hits)
    status = (
        "matched" if complete else "provisional_match" if qualified else "unavailable_or_unmapped"
    )
    return {"status": status, "families": hits}


def _hit(session, target, kind, window, value, label):
    if not isinstance(value, dict):
        return None
    if not matches(target, kind, value, session.identity["color"], label):
        return None
    source = reference(value, target, kind, label)
    if source is None:
        return None
    return {
        "family": kind,
        "window": window,
        "reason": "independently_checked_public_example",
        "source": source,
        "coverage_complete": _complete(value, target, kind, window, label),
    }


def _hits(session, target, raw, label):
    return [
        hit
        for (kind, window), value in raw.items()
        if (hit := _hit(session, target, kind, window, value, label)) is not None
    ]
