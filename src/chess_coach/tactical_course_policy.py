"""Choose the immutable course policy for an explicit selection."""

from .tactical_course_choice import BACKRANK_PAIR, BACKRANK_SELECTION, from_pairs, pairs
from .tactical_course_choice import SLICE_SECONDS as SELECTED_SECONDS
from .tactical_course_contract import (
    CONTRACTS,
    DEFAULT_MATE_VERSION,
    FORK_PAIR,
    MIXED_SELECTED_VERSION,
    NAMED,
    SELECTED,
    SELECTED_BACKRANK_POLICY,
    SELECTED_BACKRANK_VERSION,
    SELECTED_FORK_ROLES_VERSION,
    SELECTED_MATE_VERSION,
    SELECTED_PROTECTION_ROLES_VERSION,
    SELECTED_ROLES_VERSION,
    THEMATIC_SELECTED_VERSION,
)


def policy(selected):
    if selected is None:
        version = DEFAULT_MATE_VERSION
        return version, *CONTRACTS[version], None
    if selected == BACKRANK_SELECTION:
        return (
            SELECTED_BACKRANK_VERSION,
            SELECTED_BACKRANK_POLICY,
            [BACKRANK_PAIR],
            SELECTED_SECONDS,
        )
    chosen = pairs(selected)
    versions = {
        (("hanging_piece", "execute"),): SELECTED_ROLES_VERSION,
        (FORK_PAIR,): SELECTED_FORK_ROLES_VERSION,
        (("hanging_piece", "prevent"),): SELECTED_PROTECTION_ROLES_VERSION,
    }
    default = MIXED_SELECTED_VERSION if len(chosen) > 1 else THEMATIC_SELECTED_VERSION
    version = versions.get(tuple(chosen), default)
    if any(skill in {"mate_in_one", "calculation"} for skill, _ in chosen):
        version = SELECTED_MATE_VERSION
    return version, CONTRACTS[version][0], chosen, SELECTED_SECONDS


def pairs_for(kind, saved_pairs):
    contract = CONTRACTS[kind]
    if kind not in SELECTED:
        return contract[1]
    result = from_pairs(saved_pairs, backrank=kind == SELECTED_BACKRANK_VERSION)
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
