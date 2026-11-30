"""Validate version-bound saved selections and their coverage bounds."""

from .tactical_course_choice import from_pairs
from .tactical_course_contract import (
    CONTRACTS,
    MIXED_BACKRANK_VERSION,
    MIXED_SELECTED_VERSION,
    NAMED,
    SELECTED,
    SELECTED_BACKRANK_VERSION,
)
from .tactical_course_protection import PER_BAND


def pairs_for(kind, saved_pairs):
    contract = CONTRACTS[kind]
    if kind not in SELECTED:
        return contract[1]
    result = from_pairs(
        saved_pairs,
        backrank=kind == SELECTED_BACKRANK_VERSION,
        mixed_backrank=kind == MIXED_BACKRANK_VERSION,
    )
    if kind == MIXED_SELECTED_VERSION and len(result) < 2:
        raise ValueError("mixed selection requires multiple pairs")
    required = [("hanging_piece", "execute")] if kind in NAMED else contract[1]
    if required is not None and result != required:
        raise ValueError(
            {
                SELECTED_BACKRANK_VERSION: "selected back-rank defense differs",
                **dict.fromkeys(NAMED, "named capture selection differs"),
            }.get(kind, "selected fork differs")
        )
    return result


def bounds(selection, pairs, modern):
    if modern and selection.get("protection_per_band") != PER_BAND:
        raise ValueError("protection scan bound changed")
    omitted = selection["unexamined_ranked_groups"]
    if type(omitted) is not int or not 0 <= omitted <= len(pairs):
        raise ValueError("invalid preview ranking coverage")
    if not isinstance(selection["unavailable"], list) or len(selection["unavailable"]) > 2 * len(
        pairs
    ):
        raise ValueError("invalid preview omissions")
