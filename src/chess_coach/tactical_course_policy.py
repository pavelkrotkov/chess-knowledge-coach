"""Choose the immutable course policy for an explicit selection."""

from .tactical_course_choice import (
    BACKRANK_PAIR,
    BACKRANK_SELECTION,
    mixed_pairs,
    pairs,
)
from .tactical_course_choice import SLICE_SECONDS as SELECTED_SECONDS
from .tactical_course_contract import (
    CONTRACTS,
    DEFAULT_BACKRANK_VERSION,
    DEFAULT_MATE_VERSION,
    FORK_PAIR,
    MIXED_BACKRANK_VERSION,
    MIXED_SELECTED_VERSION,
    SELECTED_BACKRANK_POLICY,
    SELECTED_BACKRANK_VERSION,
    SELECTED_FORK_ROLES_VERSION,
    SELECTED_MATE_VERSION,
    SELECTED_PROTECTION_ROLES_VERSION,
    SELECTED_ROLES_VERSION,
    THEMATIC_SELECTED_VERSION,
)
from .tactical_course_request_contract import VERSION as LEGACY_REQUEST_VERSION
from .tactical_course_request_contract import _selection_valid


def policy(selected):
    if selected is None:
        version = DEFAULT_BACKRANK_VERSION
        return version, *CONTRACTS[version], None
    if selected == BACKRANK_SELECTION:
        return (
            SELECTED_BACKRANK_VERSION,
            SELECTED_BACKRANK_POLICY,
            [BACKRANK_PAIR],
            SELECTED_SECONDS,
        )
    if isinstance(selected, list) and BACKRANK_SELECTION[0] in selected:
        chosen = mixed_pairs(selected)
        return (
            MIXED_BACKRANK_VERSION,
            CONTRACTS[MIXED_BACKRANK_VERSION][0],
            chosen,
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


def request_policy(version, selected, *, select=policy):
    if version is None:
        return select(selected)
    if not _selection_valid({"version": version, "selection": selected}):
        raise ValueError("course request selection differs")
    if version == LEGACY_REQUEST_VERSION:
        return DEFAULT_MATE_VERSION, *CONTRACTS[DEFAULT_MATE_VERSION], None
    return select(selected)
